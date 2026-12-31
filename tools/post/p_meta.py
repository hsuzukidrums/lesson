"""インスタ・Facebookページ・Threads への投稿（Meta 公式API。AIもWindsorも使わない）。
鍵（GitHub の Secrets）:
  ページの鍵 … Dropbox /post-bot/meta.json（tools/post/meta_keys.py が作る。期限なし）。インスタもこれで出す。META_PAGE_TOKEN でも可
  THREADS_TOKEN    … Threads のトークン（60日。週1回ここで自動更新し、Dropbox の /post-bot/threads_token.json に保存）
アカウントid（公開情報なので既定値あり。変える時だけ環境変数で上書き）: IG_USER_ID / FB_PAGE_ID
"""
import contextlib, datetime as dt, json, os, re, time, urllib.error, urllib.parse, urllib.request
import media
from errors import NotSent, Rejected

GRAPH = "https://graph.facebook.com/v23.0"
GRAPH_VIDEO = "https://graph-video.facebook.com/v23.0"
THREADS = "https://graph.threads.net/v1.0"
IG_USER_ID = os.environ.get("IG_USER_ID") or "17841409062769901"
FB_PAGE_ID = os.environ.get("FB_PAGE_ID") or "100347286253225"
VIDEO_EXT = (".mp4", ".mov", ".m4v")


_meta = None


class ApiError(RuntimeError):
    def __init__(self, msg, code):
        super().__init__(msg)
        self.code = code


@contextlib.contextmanager
def before_send():
    """この中の失敗は、まだ何も出していない（次の回にやり直せる）。"""
    try:
        yield
    except (Exception, SystemExit) as e:
        raise NotSent(str(e)) from e


@contextlib.contextmanager
def sending():
    """出す送信そのもの。4xx は断られた（出ていない）。時間切れや5xxは出たかどうか分からない。"""
    try:
        yield
    except ApiError as e:
        # 「一時的なエラー」は、4xxでも実は出ていることがあるので「断られた」にしない
        if 400 <= e.code < 500 and not re.search(r'"is_transient"\s*:\s*true|"code"\s*:\s*[12]\s*[,}]', str(e)):
            raise Rejected(str(e)) from e
        raise


def page_token():
    """ページの鍵：Dropbox の /post-bot/meta.json（meta_keys.py が保存）→ なければ META_PAGE_TOKEN。"""
    global _meta, IG_USER_ID
    if _meta is None:
        try:
            _meta = media.read_json("/post-bot/meta.json") or {}
        except Exception:
            _meta = {}
        if _meta.get("ig_user_id") and not os.environ.get("IG_USER_ID"):
            IG_USER_ID = _meta["ig_user_id"]
    tok = _meta.get("page_token") or os.environ.get("META_PAGE_TOKEN")
    if not tok:
        _meta = None  # 読めなかったときは覚えない（次の予約で読み直す）
        raise RuntimeError("Meta の鍵がまだありません（Actions の「Meta鍵の作り替え」を先に動かす）")
    return tok


def _call(method, url, params, timeout=300):
    data = urllib.parse.urlencode(params).encode()
    if method == "GET":
        req = urllib.request.Request(url + "?" + data.decode())
    else:
        req = urllib.request.Request(url, data, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:600]
        for k in ("access_token",):  # ログに鍵を出さない
            body = body.replace(params.get(k, "\0"), "***")
        raise ApiError(f"Meta API {e.code} {url.split('?')[0]}: {body}", e.code) from None


def _wait(url, token, field, ok, bad, minutes=15):
    for _ in range(minutes * 6):
        r = _call("GET", url, {"fields": field + ",status", "access_token": token}) if field == "status_code" else \
            _call("GET", url, {"fields": field, "access_token": token})
        st = r.get(field)
        if st == ok:
            return
        if st in bad:
            why = str(r.get("status") or "")[:300]  # インスタが返すエラーの文（鍵は含まれない）
            raise RuntimeError(f"処理に失敗しました（{st}）{('：' + why) if why else ''}。投稿していません")
        time.sleep(10)
    raise RuntimeError("処理が終わらないので中止しました。投稿していません")


# ---------- Instagram ----------
def instagram(it):
    with before_send():
        tok = page_token()
        kind = it["kind"]
        if it.get("reel_id"):  # 過去のリールをそのままストーリーに：その日に元の動画のURLを取り直す
            info = _call("GET", f"{GRAPH}/{it['reel_id']}", {"fields": "media_url,media_type,owner,media_product_type", "access_token": tok})
            if str((info.get("owner") or {}).get("id")) != str(IG_USER_ID):  # 自分のアカウントの投稿だけ
                raise RuntimeError("元の投稿が鈴木さんのアカウントのものと確認できません（投稿していません）")
            if info.get("media_type") != "VIDEO":
                raise RuntimeError(f"元の投稿が動画ではありません（{info.get('media_type')}）。投稿していません")
            url, is_video = info.get("media_url"), True
            if not url:
                raise RuntimeError("元のリールの動画URLを取れませんでした（投稿していません）")
        else:
            url = media.temp_link(it["media"])
            is_video = it["media"].lower().endswith(VIDEO_EXT)
        p = {"access_token": tok}
        if kind in ("reel", "trial"):
            p.update(media_type="REELS", video_url=url, caption=it.get("caption", ""), share_to_feed="true")
            if kind == "trial":
                p["trial_params"] = json.dumps({"graduation_strategy": "MANUAL"})  # 自動切り替えは使わない
            if it.get("cover_offset_ms") is not None:
                p["thumb_offset"] = str(it["cover_offset_ms"])
        elif kind == "story":
            p["media_type"] = "STORIES"
            p["video_url" if is_video else "image_url"] = url
        else:  # image
            p.update(image_url=url, caption=it.get("caption", ""))
        cid = _call("POST", f"{GRAPH}/{IG_USER_ID}/media", p)["id"]
        _wait(f"{GRAPH}/{cid}", tok, "status_code", "FINISHED", {"ERROR", "EXPIRED"})
    with sending():
        mid = _call("POST", f"{GRAPH}/{IG_USER_ID}/media_publish", {"creation_id": cid, "access_token": tok})["id"]
    link = ""
    try:
        link = _call("GET", f"{GRAPH}/{mid}", {"fields": "permalink", "access_token": tok}).get("permalink", "")
    except Exception:  # noqa: BLE001  もう出ているので、ここの失敗では落とさない
        pass  # ストーリーは permalink がないことがある
    return {"id": mid, "url": link}


# ---------- Facebook ページ ----------
def facebook(it):
    with before_send():
        tok = page_token()
        kind, text = it["kind"], it.get("text") or it.get("caption") or ""
        url = media.temp_link(it["media"]) if kind in ("video", "photo") else None
    if kind == "video":
        p = {"file_url": url, "description": text, "access_token": tok}
        if it.get("title"):
            p["title"] = it["title"]
        with sending():
            vid = _call("POST", f"{GRAPH_VIDEO}/{FB_PAGE_ID}/videos", p)["id"]
        return {"id": vid, "url": f"https://www.facebook.com/{FB_PAGE_ID}/videos/{vid}"}
    if kind == "photo":
        with sending():
            r = _call("POST", f"{GRAPH}/{FB_PAGE_ID}/photos", {"url": url, "caption": text, "access_token": tok})
        pid = r.get("post_id") or r["id"]
        return {"id": pid, "url": f"https://www.facebook.com/{pid}"}
    p = {"message": text, "access_token": tok}
    if it.get("link"):
        p["link"] = it["link"]
    with sending():
        pid = _call("POST", f"{GRAPH}/{FB_PAGE_ID}/feed", p)["id"]
    return {"id": pid, "url": f"https://www.facebook.com/{pid}"}


def video_status(vid):
    """FBに出した動画の処理の様子（ready / processing / error / expired）。読むだけ。"""
    r = _call("GET", f"{GRAPH}/{vid}", {"fields": "status", "access_token": page_token()}, timeout=30)
    return (r.get("status") or {}).get("video_status")


# ---------- Threads ----------
STORE = "/post-bot/threads_token.json"


def threads_token():
    """Dropbox に保存した新しい方を使い、7日たっていたら更新して保存し直す。"""
    saved = None
    try:
        saved = media.read_json(STORE)
    except Exception:
        pass
    tok = (saved or {}).get("token") or os.environ["THREADS_TOKEN"]
    last = (saved or {}).get("refreshed_at")
    age = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(last)).days if last else 99
    if age >= 7:
        try:
            r = _call("GET", "https://graph.threads.net/refresh_access_token",
                      {"grant_type": "th_refresh_token", "access_token": tok})
            tok = r["access_token"]
            media.write_json(STORE, {"token": tok, "refreshed_at": dt.datetime.now(dt.timezone.utc).isoformat()})
            print("Threads の鍵を更新しました")
        except Exception as e:
            print(f"Threads の鍵の更新に失敗（今の鍵で続けます）: {e}")
    return tok


def threads(it):
    with before_send():
        tok = threads_token()
        kind, text = it["kind"], it.get("text") or ""
        p = {"access_token": tok, "text": text}
        if kind == "text":
            p["media_type"] = "TEXT"
        elif kind == "image":
            p.update(media_type="IMAGE", image_url=media.temp_link(it["media"]))
        else:
            p.update(media_type="VIDEO", video_url=media.temp_link(it["media"]))
        cid = _call("POST", f"{THREADS}/me/threads", p)["id"]
        _wait(f"{THREADS}/{cid}", tok, "status", "FINISHED", {"ERROR", "EXPIRED"})
    with sending():
        tid = _call("POST", f"{THREADS}/me/threads_publish", {"creation_id": cid, "access_token": tok})["id"]
    out = {"id": tid}
    try:
        out["url"] = _call("GET", f"{THREADS}/{tid}", {"fields": "permalink", "access_token": tok}).get("permalink", "")
    except Exception:  # noqa: BLE001  もう出ているので、ここの失敗では落とさない
        pass
    if it.get("reply"):
        try:
            rid = _call("POST", f"{THREADS}/me/threads", {"access_token": tok, "media_type": "TEXT", "text": it["reply"], "reply_to_id": tid})["id"]
            time.sleep(5)
            out["reply_id"] = _call("POST", f"{THREADS}/me/threads_publish", {"creation_id": rid, "access_token": tok})["id"]
        except (Exception, SystemExit) as e:  # 本体は出ている
            out["reply_error"] = str(e)[:200]
    return out
