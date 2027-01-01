#!/usr/bin/env python3
"""SNSの毎朝の数字と、鈴木さんと決めた基準の計算（AIは使わない・読み取りだけ・投稿しない）。
結果は Dropbox の非公開の場所に置く（このリポジトリは公開なので数字は置かない）:
  /sns-analysis/daily.md（最新）, /sns-analysis/daily/YYYY-MM-DD.md, /sns-analysis/history.json
基準（SNS分析スレッドの分析台帳より）:
  - トライアルのシェア候補: 3日前後で 保存15以上 かつ 3秒離脱55%以下。保存45以上なら離脱60%まで。
    インスタ既出（昔の投稿の再アップ）は、昔の投稿の数字を上回った時だけ候補（ここでは判定できないので「要確認」と出す）。
  - 目標: インスタ 2027/5/31 までに 11,000人、2027年末に 20,000人（2026/12/24 鈴木さんOK）。
鍵: Meta はDropboxの /post-bot/meta.json（予約・アップ係と同じ）、YouTube は YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN（無ければYouTubeは飛ばす）。
"""
import datetime as dt, glob, json, os, statistics, sys, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "post"))
import media  # noqa: E402
import p_meta  # noqa: E402

JST = dt.timezone(dt.timedelta(hours=9))
NOW = dt.datetime.now(JST)
TODAY = NOW.date()
GOAL, GOAL_DAY = 11000, dt.date(2027, 5, 31)
OUT = "/sns-analysis"


def http_json(url, headers=None, data=None):
    req = urllib.request.Request(url, data, headers or {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def med(xs):
    return int(statistics.median(xs)) if xs else 0


# ---------- 再生が急に落ちた投稿（投稿できていても一般の人に見えていないことがあるので、早く気づくため） ----------
SEEN = {}  # SNS名 → [(投稿時刻, 種類, 題, 再生)]。各SNSの節が、数字を取れたときだけ入れる
WATCH = ("インスタ", "Facebook", "YouTube", "X")


def guard(name, f, *a):
    """ここで落ちても、ほかの数字は保存する。"""
    try:
        return f(*a)
    except Exception as e:
        print(f"⚠ {name}: {type(e).__name__}")
        return None


def low_line():
    """公開から1〜7日で、再生が1桁か、同じ種類の投稿の中央値の5%未満のものを1行で出す。"""
    ok, bad = [], []
    miss = [k for k in WATCH if k not in SEEN]
    for sns, posts in SEEN.items():
        old = [p for p in posts if 1 <= (NOW - p[0]).total_seconds() / 86400 <= 7]
        by = {}
        for p in posts:
            if (NOW - p[0]).total_seconds() >= 86400:
                by.setdefault(p[1], []).append(p[3])
        hit = [p for p in old if p[3] < 10 or p[3] < statistics.median(by[p[1]]) * 0.05]
        if hit:
            bad.append(f"{sns} {len(old)}本中{len(hit)}本（" + "、".join(f"{t:%m/%d %H:%M} {title[:16]} {v:,}回" for t, _, title, v in sorted(hit)[-5:]) + "）")
        else:
            ok.append(f"{sns}{len(old)}本" if old else f"{sns}は対象なし")
    if bad:
        s = "**⚠ 再生が急に落ちた投稿**: " + "／".join(bad) + "。ログインなしで見えるか確かめる"
    elif ok:
        s = "再生が急に落ちた投稿: " + ("見られた分ではなし" if miss else "なし")
    else:
        s = "再生が急に落ちた投稿: 調べられなかった"
    if miss:
        s += f"。**見られなかった: {'、'.join(miss)}**"
    return s + (f"（問題なし: {'、'.join(ok)}）" if ok else "") + "。TikTokは見ていない"


# ---------- Instagram ----------
def ledger_kinds():
    """予約・アップ係の記録から、インスタの投稿の種類（reel / trial など）を {投稿の番号: 種類} で返す。"""
    o = {}
    for f in glob.glob(os.path.join(HERE, "..", "..", "post-queue", "done", "*instagram*.json")):
        try:
            j = json.load(open(f, encoding="utf-8"))
            o[str(j["result"]["id"])] = j["kind"]
        except (ValueError, KeyError, TypeError):
            pass
    return o


def ig_get(path, **q):
    q["access_token"] = p_meta.page_token()
    return p_meta._call("GET", f"{p_meta.GRAPH}/{path}", q)


IG_ERR = []


def ig_insights(mid):
    base = ["views", "reach", "saved", "shares", "likes", "ig_reels_avg_watch_time"]
    for extra in (["reels_skip_rate"], []):
        try:
            d = ig_get(f"{mid}/insights", metric=",".join(base + extra))
            return {x["name"]: (x.get("values") or [{}])[0].get("value") for x in d.get("data", [])}
        except Exception as e:
            if len(IG_ERR) < 2:
                IG_ERR.append(str(e)[:300])
    return {}


def instagram():
    ig = p_meta.IG_USER_ID
    p_meta.page_token()  # IG_USER_ID を meta.json の値にそろえる
    ig = p_meta.IG_USER_ID
    prof = ig_get(ig, fields="followers_count")
    since = int((NOW - dt.timedelta(days=8)).timestamp())
    daily = {}
    try:
        d = ig_get(f"{ig}/insights", metric="follower_count", period="day", since=since, until=int(NOW.timestamp()))
        for v in d["data"][0]["values"]:
            daily[v["end_time"][:10]] = v["value"]
    except Exception as e:
        daily = {"error": str(e)[:120]}
    posts, kinds = [], ledger_kinds()
    url = f"{ig}/media"
    d = ig_get(url, fields="id,caption,timestamp,media_product_type,permalink", limit=50)
    for m in d.get("data", []):
        t = dt.datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z").astimezone(JST)
        if (NOW - t).days > 9 or m.get("media_product_type") != "REELS":
            continue
        cap = (m.get("caption") or "").split("\n")[0][:60]
        k = kinds.get(m["id"])  # 記録にある種類が正。記録にない投稿だけ、文の頭で決める
        kind = ("トライアル" if k == "trial" else "通常") if k else "通常" if cap.startswith("[Live Archive]") else "トライアル"
        posts.append({"id": m["id"], "time": t, "title": cap, "kind": kind, "permalink": m.get("permalink", ""), **ig_insights(m["id"])})
    return prof.get("followers_count"), daily, posts


def ig_section(hist):
    try:
        followers, daily, posts = instagram()
    except Exception as e:
        return [f"## インスタ\n取得できず: {str(e)[:200]}"], {}
    L = ["## インスタ"]
    prev = hist.get((TODAY - dt.timedelta(days=1)).isoformat(), {}).get("ig_followers")
    wk = hist.get((TODAY - dt.timedelta(days=7)).isoformat(), {}).get("ig_followers")
    left = GOAL - (followers or 0)
    need = left / max((GOAL_DAY - TODAY).days, 1)
    L.append(f"- フォロワー {followers:,}" + (f"（前日比 {followers - prev:+,}）" if prev else "")
             + (f"／7日で {followers - wk:+,}（1日平均 {(followers - wk) / 7:.0f}）" if wk else ""))
    L.append(f"- 目標まで {left:,}人。必要ペース 1日 {need:.0f}人")
    L += [f"- 投稿ごとの数字の取得エラー: {e}" for e in IG_ERR]
    if isinstance(daily, dict) and "error" not in daily:
        L.append("- 日別のフォロー増: " + "、".join(f"{k[5:]} {v:+}" for k, v in sorted(daily.items())))
    # 候補
    cand, rows = [], []
    for p in sorted(posts, key=lambda x: x["time"]):
        age = (NOW - p["time"]).total_seconds() / 86400
        sk = p.get("reels_skip_rate")
        sk = sk / 100 if isinstance(sk, (int, float)) and sk > 1 else sk
        sv, sh, vw = p.get("saved") or 0, p.get("shares") or 0, p.get("views") or 0
        skt = f"{sk*100:.0f}%" if isinstance(sk, (int, float)) else "—"
        rows.append(f"| {p['time']:%m/%d %H:%M} | {p['kind']} | {p['title'][:34]} | {vw:,} | {sv} | {sh} | {skt} | {age:.1f}日 |")
        if p["kind"] == "トライアル" and 2.5 <= age <= 4.5 and isinstance(sk, (int, float)):
            if (sv >= 15 and sk <= 0.55) or (sv >= 45 and sk <= 0.60):
                cand.append(f"- **シェア候補** {p['title']}（{p['time']:%m/%d %H:%M}）{vw:,}回・保存{sv}・シェア{sh}・離脱{skt}。インスタ既出なら昔の投稿を上回っているか要確認。{p.get('permalink','')}")
    SEEN["インスタ"] = [(p["time"], p["kind"], p["title"], p["views"]) for p in posts if p.get("views") is not None]
    if posts and not SEEN["インスタ"]:  # 投稿はあるのに再生が1本も取れない
        del SEEN["インスタ"]
    L.append("\n### 今日動くこと")
    L += cand or ["- なし"]
    # 出だしの見直し（12/22：再生は3秒離脱で決まる。45%未満 中央値6,183回、65%超 1,901回）
    recut, good, sks = [], [], []
    for p in sorted(posts, key=lambda x: x["time"]):
        age = (NOW - p["time"]).total_seconds() / 86400
        sk = p.get("reels_skip_rate")
        sk = sk / 100 if isinstance(sk, (int, float)) and sk > 1 else sk
        if p["kind"] != "トライアル" or not isinstance(sk, (int, float)) or age < 0.5 or (p.get("views") or 0) < 50:
            continue
        if age <= 7:
            sks.append(sk)
        if age <= 3:
            line = f"- {p['title'][:40]}（{p['time']:%m/%d %H:%M}）離脱{sk*100:.0f}%・{p.get('views') or 0:,}回"
            if sk > 0.65:
                recut.append(line)
            elif sk < 0.45:
                good.append(line)
    L.append("\n### トライアルの出だし（3秒離脱）")
    if sks:
        L.append(f"- 直近7日の中央値 {med([round(x*100) for x in sks])}%（{len(sks)}本。目標55%以下）")
    L.append("- 出だしを切り直す候補（65%超）: " + ("" if recut else "なし"))
    L += recut
    L.append("- 通常投稿の候補（45%未満）: " + ("" if good else "なし"))
    L += good
    L.append("\n### 直近9日のリール\n| 投稿 | 種類 | 題 | 再生 | 保存 | シェア | 3秒離脱 | 経過 |\n|---|---|---|---|---|---|---|---|")
    L += rows
    slots = {}
    for p in posts:
        if p["kind"] == "トライアル" and (NOW - p["time"]).days >= 1:
            slots.setdefault(p["time"].hour, []).append(p.get("views") or 0)
    L.append("\n### トライアルの時間帯別（1日以上たったもの、再生の中央値）")
    L += [f"- {h}時台: {med(v):,}（{len(v)}本）" for h, v in sorted(slots.items())]
    return L, {"ig_followers": followers}


# ---------- YouTube ----------
def yt_section(hist):
    need = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
    if not all(os.environ.get(k) for k in need):
        return ["## YouTube\n鍵が未登録のため飛ばしました"], {}
    try:
        tok = http_json("https://oauth2.googleapis.com/token", data=urllib.parse.urlencode({
            "client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
            "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"}).encode())["access_token"]
        H = {"Authorization": "Bearer " + tok}
        api = "https://www.googleapis.com/youtube/v3/"
        ch = http_json(api + "channels?part=statistics,contentDetails&mine=true", H)["items"][0]
        st, up = ch["statistics"], ch["contentDetails"]["relatedPlaylists"]["uploads"]
        ids = [i["contentDetails"]["videoId"] for i in http_json(api + f"playlistItems?part=contentDetails&maxResults=30&playlistId={up}", H)["items"]]
        vids = http_json(api + "videos?part=snippet,statistics,status&id=" + ",".join(ids), H)["items"]
    except Exception as e:
        return [f"## YouTube\n取得できず: {str(e)[:200]}"], {}
    subs, views = int(st["subscriberCount"]), int(st["viewCount"])
    prev = hist.get((TODAY - dt.timedelta(days=1)).isoformat(), {})
    L = ["## YouTube", f"- 登録者 {subs:,}（前日比 {subs - prev.get('yt_subs', subs):+,}）、総再生 {views:,}（前日比 {views - prev.get('yt_views', views):+,}）",
         "\n### 直近10日の公開（予約中は除く）\n| 公開(JST) | 題 | 再生 | いいね | 経過 |\n|---|---|---|---|---|"]
    SEEN["YouTube"] = []
    for v in sorted(vids, key=lambda x: x["snippet"]["publishedAt"]):
        if v["status"].get("privacyStatus") != "public":
            continue
        t = dt.datetime.strptime(v["snippet"]["publishedAt"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc).astimezone(JST)
        age = (NOW - t).total_seconds() / 86400
        if age > 10:
            continue
        s = v["statistics"]
        if "viewCount" in s:
            SEEN["YouTube"].append((t, "ライブ" if "ライブ映像" in v["snippet"]["title"] else "ほか", v["snippet"]["title"], int(s["viewCount"])))
        L.append(f"| {t:%m/%d %H:%M} | {v['snippet']['title'][:40]} | {int(s.get('viewCount', 0)):,} | {s.get('likeCount', '—')} | {age:.1f}日 |")
    L += yt_weekly(H)
    return L, {"yt_subs": subs, "yt_views": views}


# ---------- 毎日: 海外・翻訳・流入（YouTube Analytics）と、公式の発表の定点チェック ----------
def yt_weekly(H):
    end = TODAY - dt.timedelta(days=2)
    start = end - dt.timedelta(days=27)
    base = f"https://youtubeanalytics.googleapis.com/v2/reports?ids=channel==MINE&startDate={start}&endDate={end}&metrics=views"
    L = [f"\n### 海外・翻訳・外部流入（{start}〜{end}、28日）",
         "（吹き替え・字幕の言語別はAPIに無いので、YouTube Studioの詳細モードでだけ見られる）"]
    for title, q, n in (("国", "&dimensions=country&sort=-views&maxResults=15", 12),
                        ("題名・説明の言語", "&dimensions=videoMetadataLanguage&sort=-views&maxResults=15", 10),
                        ("外部サイト", "&dimensions=insightTrafficSourceDetail&filters=insightTrafficSourceType==EXT_URL&sort=-views&maxResults=15", 10)):
        try:
            rows = http_json(base + q, H).get("rows", [])
            L.append(f"- {title}: " + "、".join(f"{k or '区別なし'} {v:,}" for k, v in rows[:n]))
        except Exception as e:
            L.append(f"- {title}: 取得できず（{str(e)[:80]}）")
    return L


FEEDS = (("YouTube公式ブログ", "https://blog.youtube/rss/"),
         ("Creator Insider（YouTubeの中の人）", "https://www.youtube.com/feeds/videos.xml?channel_id=UCGg-UqjRgzhYDPJMr-9HXCg"))


def feeds_section():
    import re
    L = ["## 公式の発表（直近7日の新着の題だけ）"]
    for name, url in FEEDS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            xml = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
            items = re.findall(r"<(?:item|entry)>(.*?)</(?:item|entry)>", xml, re.S)
            new = []
            for it in items[:20]:
                t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", it, re.S)
                d = re.search(r"<(?:pubDate|published)>(.*?)</", it, re.S)
                l = re.search(r"<link>(.*?)</link>|<link[^>]*href=\"([^\"]+)\"", it, re.S)
                when = None
                if d:
                    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z"):
                        try:
                            when = dt.datetime.strptime(d.group(1).strip().replace("GMT", "+0000"), fmt)
                            break
                        except ValueError:
                            pass
                if when and (NOW - when).days <= 7 and t:
                    new.append(f"- {name}: {t.group(1).strip()[:80]} {(l.group(1) or l.group(2) or '').strip() if l else ''}")
            L += new or [f"- {name}: 新着なし"]
        except Exception as e:
            L.append(f"- {name}: 取得できず（{str(e)[:60]}）")
    return L


# ---------- X ----------
def x_group(txt):
    """本人Xの投稿の種類。"""
    return "ライブ映像アーカイブ" if "ライブ映像アーカイブ" in txt else "告知" if any(k in txt for k in ("本日", "明日", "来週", "【", "(月)", "(火)", "(水)", "(木)", "(金)", "(土)", "(日)")) else "そのほか"


def x_section():
    path = os.path.join(HERE, "..", "x", "metrics_log.jsonl")
    if not os.path.exists(path):
        return ["## 本人X\n記録なし"]
    last = {}
    for line in open(path, encoding="utf-8"):
        try:
            r = json.loads(line)
            last[r["id"]] = r
        except Exception:
            pass
    since = (NOW - dt.timedelta(days=10)).astimezone(dt.timezone.utc).isoformat()[:19]
    groups = {"ライブ映像アーカイブ": [], "告知": [], "そのほか": []}
    top = []
    for r in last.values():
        if r.get("created_at", "")[:19] < since:
            continue
        txt, imp = r.get("text_head", ""), (r.get("public") or {}).get("impression_count", 0)
        if txt.startswith("@") or txt.startswith("https://t.co"):
            continue  # 返信と、リンクだけの返信は数えない
        g = x_group(txt)
        groups[g].append(imp)
        if r.get("checked", 0) > NOW.timestamp() - 2 * 86400 and not txt.startswith("RT @"):  # 古い記録とリポストは判定しない
            t = dt.datetime.strptime(r["created_at"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc).astimezone(JST)
            SEEN.setdefault("X", []).append((t, g, txt.replace("\n", " "), imp))
        top.append((imp, txt.replace("\n", " ")[:30]))
    L = ["## 本人X（直近10日、表示回数の中央値）"]
    L += [f"- {g}: {med(v):,}（{len(v)}本）" for g, v in groups.items()]
    L += [f"- 上位: {i:,} {t}" for i, t in sorted(top, reverse=True)[:3]]
    return L


def facebook_section(hist):
    """Facebookページのフォロワーと、直近10日の動画の再生。"""
    try:
        n = ig_get(p_meta.FB_PAGE_ID, fields="followers_count").get("followers_count")
    except Exception as e:
        return ["## Facebook", f"取得できず: {str(e)[:200]}", ""], {}
    prev = hist.get((TODAY - dt.timedelta(days=1)).isoformat(), {}).get("fb_followers")
    L = ["## Facebook", f"- フォロワー {n:,}" + (f"（前日比 {n - prev:+,}）" if prev else "")] if n is not None else ["## Facebook"]
    try:
        d = ig_get(f"{p_meta.FB_PAGE_ID}/videos", type="uploaded", fields="created_time,title,description,views", limit=40)
        rows = []
        for v in d.get("data", []):
            t = dt.datetime.strptime(v["created_time"], "%Y-%m-%dT%H:%M:%S%z").astimezone(JST)
            if (NOW - t).days < 10 and v.get("views") is not None:
                rows.append((t, "動画", (v.get("title") or v.get("description") or "").split("\n")[0], int(v["views"])))
        if any(v.get("views") is not None for v in d.get("data", [])):
            SEEN["Facebook"] = rows
        else:
            L.append("- 動画の再生: 数字が1本も返らなかった")
            return L + [""], {"fb_followers": n} if n is not None else {}
        L += ["- 直近10日の動画の再生: " + ("、".join(f"{t:%m/%d %H:%M} {v:,}" for t, _, _, v in sorted(rows)) or "なし")]
    except Exception as e:
        L.append(f"- 動画の再生: 取得できず（{str(e)[:200]}）")
    return L + [""], {"fb_followers": n} if n is not None else {}


def threads_section(hist):
    """Threadsのフォロワー数（公式のしくみ。鍵に数字の許可がなければ、その旨だけ）。"""
    if not os.environ.get("THREADS_TOKEN"):
        return [], {}
    try:
        tok = p_meta.threads_token()
        d = http_json(f"{p_meta.THREADS}/me/threads_insights?" + urllib.parse.urlencode({"metric": "followers_count", "access_token": tok}))
        n = int(d["data"][0]["total_value"]["value"])
    except Exception as e:
        return ["## Threads", f"取得できず: {type(e).__name__}", ""], {}
    prev = hist.get((TODAY - dt.timedelta(days=1)).isoformat(), {}).get("th_followers")
    return ["## Threads", f"- フォロワー {n:,}" + (f"（前日比 {n - prev:+,}）" if prev else ""), ""], {"th_followers": n}


def main():
    readable = True
    try:
        hist = media.read_json(f"{OUT}/history.json") or {}
    except Exception:  # 読めないときは上書きしない（過去の数字を消さない）
        hist, readable = {}, False
    ig, ig_h = ig_section(hist)
    yt, yt_h = yt_section(hist)
    fb, fb_h = facebook_section(hist)
    th, th_h = threads_section(hist)
    x = guard("本人X", x_section) or ["## 本人X\n調べられなかった"]
    low = guard("再生が急に落ちた投稿", low_line) or "再生が急に落ちた投稿: 調べられなかった"
    body = "\n".join([f"# SNSの数字 {TODAY}（{NOW:%H:%M} JST、自動）", "", low, ""] + ig + [""] + fb + th + yt + [""] + x
                     + [""] + feeds_section()) + "\n"
    hist[TODAY.isoformat()] = {**hist.get(TODAY.isoformat(), {}), **ig_h, **fb_h, **th_h, **yt_h}
    if "--dry" in sys.argv:
        print(body)
        return
    media.upload(f"{OUT}/daily.md", body.encode())
    media.upload(f"{OUT}/daily/{TODAY}.md", body.encode())
    if readable:
        media.write_json(f"{OUT}/history.json", hist)
    else:
        print("⚠ history.json を読めなかったので、今日は上書きしない")
    print("Dropbox に保存しました")
    miss = [n for n, bad in (("インスタ", not ig_h.get("ig_followers")), ("インスタの投稿ごとの数字", bool(IG_ERR)), ("YouTube", not yt_h)) if bad]
    if miss:  # 取れた分は保存してから落とす（alert-on-failure が知らせる。理由は公開の記録に書かず daily.md を見る）
        print("取れなかった数字：" + "、".join(miss))
        sys.exit(1)


if __name__ == "__main__":
    main()
