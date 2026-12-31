#!/usr/bin/env python3
"""FB・Threads 1日3本（9:00/12:00/19:00）の予定表から、予約・アップ係の投稿を作る。

予定表：Dropbox /post-bot/fb_plan.json（12/18に切り替え。もとは facebook/daily/queue.json。鈴木さんOK済み 12/10「1日3本」）。gitの写しには戻らない
  - Facebook：動画が Dropbox /sns_queue/fb/<yt>.mp4|.mov（または項目の src が /sns_queue/ のもの）に
    届いていて、まだ予約されていない（fb_video がない）なら、その時刻の投稿を作る。
  - Threads：まだ出ていない（threads がない）なら、静止画 /sns_queue/threads_<yt>.jpg を使って
    その時刻の画像投稿を作る。静止画がなく動画があれば、動画の40%の所から作って置く。リンクは載せない。
  - FBの個人ページへのシェア用の一覧 post-queue/fb_share.json を、FBに出た分から作る（シェアは拡張機能がする）。
文は予定表の text をそのまま使う（打ち直さない）。何も投稿しない（投稿は run.py が時刻に出す）。

  python3 tools/post/fb_sync.py            # 投稿を作る
  python3 tools/post/fb_sync.py --dry-run  # 作るものを表示だけ
"""
import datetime as dt
import json
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
Q = ROOT / "post-queue"
SHARE = Q / "fb_share.json"
PLAN_DROPBOX = "/post-bot/fb_plan.json"
JST = dt.timezone(dt.timedelta(hours=9))
OK_LEGACY = "既存の予定表の枠（鈴木さん12/10「ok」×2：1日3本。12/18に鈴木さんOKでDropboxの予定表へ切り替えた時点の表）"
sys.path.insert(0, str(ROOT / "tools/post"))


def item_path(e, platform):
    return Q / "items" / f"{e['date']}_{e['time'].replace(':', '')}_{platform}_{e['yt']}.json"


def made(e, platform):
    name = item_path(e, platform).name
    return (Q / "items" / name).exists() or (Q / "done" / name).exists()


def write(path, obj, dry):
    print(("（表示だけ）" if dry else "作成 ") + path.name)
    if not dry:
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def find_video(media, e):
    for ext in ("mp4", "mov"):
        p = f"/sns_queue/fb/{e['yt']}.{ext}"
        if media.exists(p):
            return p, False
    src = e.get("src") or ""
    if src.startswith("/sns_queue/") and media.exists(src):
        return src, True  # 他のSNSと共用なので消さない
    return None, False


def make_still(media, video, yt):
    import shutil
    if not shutil.which("ffmpeg"):  # GitHubの実行環境には入っていないので、要るときだけ入れる
        subprocess.run("sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg", shell=True, check=True, timeout=300,
                       stdout=subprocess.DEVNULL)
    with tempfile.TemporaryDirectory() as d:
        v = media.download(video, os.path.join(d, "v"))
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", v],
                                   capture_output=True, text=True, check=True, timeout=60).stdout.strip())
        jpg = os.path.join(d, "s.jpg")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{dur * 0.4:.2f}", "-i", v, "-frames:v", "1", "-q:v", "2", jpg], check=True, timeout=120)
        path = f"/sns_queue/threads_{yt}.jpg"
        media.upload(path, open(jpg, "rb").read())
        return path


ADD_DIR = "/sns_queue/fb_plan_add"
DONE_DIR = "/sns_queue/fb_plan_add_done"


marked, HELD = [], set()


def ingest(plan, media):
    """動画編集・FB担当が Dropbox /post-bot/fb_plan_add/<日付>_<時刻>_<yt>.json（1枠1ファイル）を置くと、予定表に足す。
    足したら /sns_queue/fb_plan_add_done/ に移す。同じ日時に別の動画の枠が印なしであれば置き換える。"""
    try:
        files = media._rpc("files/list_folder", {"path": ADD_DIR})["entries"]
    except Exception:  # noqa: BLE001 （フォルダがまだない）
        return False
    changed = False
    for f in files:
        if not f["name"].endswith(".json"):
            continue
        try:
            e = media.read_json(f"{ADD_DIR}/{f['name']}")
            if e.get("threads_done"):  # ほかの方法でThreadsに出し済みの印（二重に出さないため。何も投稿しない）
                cur = next((x for x in plan if all(x.get(k) == e.get(k) for k in ("date", "time", "yt"))), None)
                if not cur:  # 印が予定表の枠と合わない：直るまで同じ yt のThreads投稿は作らない
                    hold_unmatched(plan, str(e.get("yt") or ""), f["name"])
                    continue
                if not cur.get("threads"):
                    cur["threads"] = str(e["threads_done"])
                    changed = True
                waiting = Q / "items" / item_path(cur, "threads").name
                if waiting.exists():
                    waiting.unlink()
                print(f"Threads出し済みの印を付けた {f['name']}")
                marked.append(f["name"])  # 片付けるのは予定表を保存できてから
                continue
            assert all(e.get(k) for k in ("date", "time", "yt", "text", "ok")), "date/time/yt/text/ok（鈴木さんのOKの記録）が要る"
            cur = next((x for x in plan if x["date"] == e["date"] and x["time"] == e["time"]), None)
            if e.get("text_fix"):  # 文の直しだけ：作成済み（まだ出ていない）の投稿の文と、FBに予約済みの動画の文も直す
                assert cur and cur["yt"] == e["yt"], "直す枠が予定表にない（日付・時刻・yt が合わない）"
                if cur.get("threads") or cur.get("shared"):
                    print(f"⚠ {f['name']}: Threadsに出し済み・シェア済みの枠の文は直せない")
                    tell_once(f["name"], "出し済みの枠の文は直せない")
                    continue
                if e.get("fb_video") and not cur.get("fb_video"):  # 出した記録（印）がまだ予定表に反映されていないとき、文を直す側が動画のidを渡せる
                    cur["fb_video"] = e["fb_video"]
                if cur["text"] != e["text"]:
                    if cur.get("fb_video"):  # すでにFBに予約済み：その動画の説明を直す。直せなければ何も変えない
                        import p_meta
                        try:
                            p_meta._call("POST", f"{p_meta.GRAPH}/{cur['fb_video']}", {"description": e["text"], "access_token": p_meta.page_token()})
                        except Exception as gx:  # noqa: BLE001  直せなかった：何も変えず、1回だけ知らせて failed に移す（毎回くり返さない）
                            print(f"⚠ {f['name']}: FBの予約済み動画の文を直せなかった（{str(gx)[:160]}）")
                            with open(Q / "alerts.md", "a", encoding="utf-8") as af:
                                af.write(f"- {dt.datetime.now(JST):%m/%d %H:%M} {f['name']}：FBに予約済みの動画の文を直せませんでした。人が直す必要があります（{e['date']} {e['time']}）\n")
                            try:
                                media._rpc("files/move_v2", {"from_path": f"{ADD_DIR}/{f['name']}", "to_path": f"/sns_queue/fb_plan_add_failed/{f['name']}", "autorename": True})
                            except Exception:  # noqa: BLE001
                                media._rpc("files/create_folder_v2", {"path": "/sns_queue/fb_plan_add_failed"})
                                media._rpc("files/move_v2", {"from_path": f"{ADD_DIR}/{f['name']}", "to_path": f"/sns_queue/fb_plan_add_failed/{f['name']}", "autorename": True})
                            continue
                        print(f"FBの予約済み動画の文を直した {cur['fb_video']}")
                    for platform in ("facebook", "threads"):
                        ip = Q / "items" / item_path(cur, platform).name
                        if ip.exists():
                            it = json.loads(ip.read_text())
                            it["text"] = e["text"]
                            ip.write_text(json.dumps(it, ensure_ascii=False, indent=1) + "\n")
                    cur["text"] = e["text"]
                    cur["text_note"] = e.get("note") or "文の直し（text_fix）"
                    changed = True
                    print(f"文を直した {f['name']}")
                media._rpc("files/move_v2", {"from_path": f"{ADD_DIR}/{f['name']}", "to_path": f"{DONE_DIR}/{f['name']}", "autorename": True})
                continue
            if cur and cur["yt"] != e["yt"]:
                if cur.get("fb_video") or cur.get("threads") or cur.get("shared") or made(cur, "facebook") or made(cur, "threads"):
                    print(f"⚠ {f['name']}: 同じ日時に出し済み・作成済みの枠があるので置き換えない")
                    tell_once(f["name"], "同じ日時に出し済みの枠がある")
                    continue
                plan.remove(cur)
                cur = None
            if not cur:
                plan.append({k: e[k] for k in ("date", "time", "yt", "title", "text", "ok", "src", "replace_old_fb", "again") if k in e})
                changed = True
                print(f"予定表に足した {f['name']}")
            elif any(cur.get(k) != e.get(k) for k in ("text", "title", "ok")):
                if cur.get("fb_video") or cur.get("threads") or cur.get("shared") or made(cur, "facebook") or made(cur, "threads"):
                    print(f"⚠ {f['name']}: 出し済み・作成済みの枠の文は直せないので置き換えなかった")
                    tell_once(f["name"], "出し済みの枠の文は直せない")
                else:
                    cur.update({k: e[k] for k in ("text", "title", "ok") if k in e})
                    changed = True
                    print(f"文を直した {f['name']}")
            try:
                media._rpc("files/move_v2", {"from_path": f"{ADD_DIR}/{f['name']}", "to_path": f"{DONE_DIR}/{f['name']}",
                                             "autorename": True})
            except Exception:  # noqa: BLE001
                media._rpc("files/create_folder_v2", {"path": DONE_DIR})
                media._rpc("files/move_v2", {"from_path": f"{ADD_DIR}/{f['name']}", "to_path": f"{DONE_DIR}/{f['name']}",
                                             "autorename": True})
        except Exception as x:  # noqa: BLE001
            print(f"⚠ {f['name']} を取り込めなかった（{type(x).__name__}: {str(x)[:100]}）")
            if not isinstance(x, OSError):  # 一時的な通信の失敗は次の回に任せる
                tell_once(f["name"], "OKの記録か項目が足りない" if isinstance(x, AssertionError) else type(x).__name__)
    if changed:
        plan.sort(key=lambda x: (x["date"], x["time"]))
    return changed


def tell_once(name, msg):
    """取り込めない追加ファイルは、1ファイルにつき1回だけ知らせる。"""
    mark = f"{name}：予定の追加を取り込めません"
    alerts = Q / "alerts.md"
    if not alerts.exists() or mark not in alerts.read_text(encoding="utf-8"):
        with open(alerts, "a", encoding="utf-8") as af:
            af.write(f"- {dt.datetime.now(JST):%m/%d %H:%M} {mark}（{msg}）\n")


def hold_unmatched(plan, yt, name):
    """合わない印：同じ yt のThreads投稿を止め、待っているファイルを消し、1回だけ知らせる。"""
    HELD.add(yt)
    for x in plan:
        if x.get("yt") == yt:
            waiting = Q / "items" / item_path(x, "threads").name
            if waiting.exists():
                waiting.unlink()
    alerts = Q / "alerts.md"
    if not alerts.exists() or name not in alerts.read_text(encoding="utf-8"):
        with open(alerts, "a", encoding="utf-8") as af:
            af.write(f"- {dt.datetime.now(JST):%m/%d %H:%M} {name}：Threads出し済みの印が予定表の枠と合いません。直るまで同じ動画のThreadsは出しません\n")
    print(f"⚠ {name}: 印が予定表の枠と合わない")


def finish_marks(media):
    """予定表を保存できたあとで、使った印のファイルを片付ける。"""
    for name in marked:
        try:
            media._rpc("files/move_v2", {"from_path": f"{ADD_DIR}/{name}", "to_path": f"{DONE_DIR}/{name}", "autorename": True})
        except Exception as x:  # noqa: BLE001  残っても、次の回にもう一度同じ印を付けるだけ
            print(f"⚠ {name}: 片付けられなかった（{type(x).__name__}）")
    marked.clear()


def load_settings():
    p = Q / "fb_sync.json"
    return json.loads(p.read_text()) if p.exists() else {"facebook": False, "threads": False}


def mark_done(plan):
    """出た分の印を予定表に付ける（反映後は、印を付けるのはこの仕組みだけ）。"""
    changed = False
    for e in plan:
        for platform, key in (("facebook", "fb_video"), ("threads", "threads")):
            p = Q / "done" / item_path(e, platform).name
            if e.get(key) or not p.exists():
                continue
            r = json.loads(p.read_text()).get("result") or {}
            if r.get("status") == "posted" and r.get("id"):
                e[key] = r["id"]
                changed = True
    return changed


def main():
    dry = "--dry-run" in sys.argv
    import shutil
    import media
    st = load_settings()
    if dry:  # 表示だけのときは、切り替える前でも両方の予定を見せる
        st = {"facebook": True, "threads": True}
    print(f"作る：Facebook={'する' if st.get('facebook') else 'しない'} / Threads={'する' if st.get('threads') else 'しない'}"
          f"（ffmpeg {'あり' if shutil.which('ffmpeg') else 'なし：静止画を作るときだけ入れる'}）")
    # 予定表の正：Dropbox /post-bot/fb_plan.json（12/18に切り替え済み。gitの写しには戻らない）。読めない・空なら何も作らず赤くして止める
    try:
        plan = media.read_ledger(PLAN_DROPBOX)
    except Exception as x:  # noqa: BLE001
        sys.exit(f"⚠ 予定表（Dropbox）を読めない（{type(x).__name__}）。何も作らず止める")
    if not isinstance(plan, list) or not plan:
        sys.exit("⚠ 予定表（Dropbox /post-bot/fb_plan.json）が無い・空。何も作らず止める")
    now = dt.datetime.now(JST)
    today = now.strftime("%Y-%m-%d")
    changed = mark_done(plan)
    if not dry and ingest(plan, media):
        media.write_json(PLAN_DROPBOX, plan)  # 足した枠を先に保存（以後の印の書き込みは読み直して足す）
    if not dry:
        finish_marks(media)
    stills_made = 0
    for e in plan:
        try:
            at = dt.datetime.strptime(f"{e['date']} {e['time']}", "%Y-%m-%d %H:%M").replace(tzinfo=JST)
        except (KeyError, ValueError):
            continue
        if at <= now or at - now > dt.timedelta(hours=48):
            continue  # 過ぎた枠は作らない（出すかどうかは人が決める）。48時間より先はまだ見ない
        s_at = at.strftime("%Y-%m-%dT%H:%M")
        try:
            video = None
            if st.get("facebook") and not e.get("fb_video") and not made(e, "facebook"):
                video, keep = find_video(media, e)
                if video:
                    write(item_path(e, "facebook"), {"platform": "facebook", "kind": "video", "at": s_at, "text": e["text"],
                                                     "media": video, "keep": keep, "ok": e.get("ok") or OK_LEGACY, "yt": e["yt"],
                                                     **({"again": True} if e.get("again") else {})}, dry)
            if video and not dry and not e.get("threads") and not (e.get("still") and media.exists(e["still"])) \
                    and e.get("still_failed") != today and stills_made < 2:
                # Threads用の静止画は、FBの投稿で動画が消される前に作っておく
                stills_made += 1
                try:
                    e["still"] = make_still(media, video, e["yt"])
                except Exception as x:  # noqa: BLE001
                    e["still_failed"] = today
                    print(f"⚠ {s_at} 静止画を作れなかった（{type(x).__name__}）。明日まで試さない（{e['yt']}）")
                changed = True
            if st.get("threads") and not e.get("threads") and e["yt"] not in HELD and not made(e, "threads"):
                still = e.get("still")
                if not (still and media.exists(still)):
                    still = None
                    if e.get("still_failed") == today:
                        print(f"{s_at} Threads：静止画づくりが今日失敗したので明日まで試さない（{e['yt']}）")
                        continue
                    video = video or find_video(media, e)[0]
                    if video and not dry and stills_made < 2:
                        stills_made += 1
                        try:
                            still = make_still(media, video, e["yt"])
                            e["still"] = still
                        except Exception as x:  # noqa: BLE001
                            e["still_failed"] = today
                            print(f"⚠ {s_at} 静止画を作れなかった（{type(x).__name__}）。明日まで試さない（{e['yt']}）")
                        changed = True
                if still:
                    write(item_path(e, "threads"), {"platform": "threads", "kind": "image", "at": s_at, "text": e["text"],
                                                    "media": still, "ok": e.get("ok") or OK_LEGACY, "yt": e["yt"],
                                                    **({"again": True} if e.get("again") else {})}, dry)
                else:
                    print(f"{s_at} Threads：静止画も動画もまだない（{e['yt']}）")
        except Exception as x:  # noqa: BLE001
            print(f"⚠ {s_at} この枠は飛ばした（{type(x).__name__}: {str(x)[:120]}）")
    # シェア用の一覧（前に予約した分と、アプリが出した分）
    share = {s["reel_url"]: s for s in (json.loads(SHARE.read_text()) if SHARE.exists() else [])}
    for e in plan:
        if e.get("fb_video"):
            url = f"https://www.facebook.com/reel/{e['fb_video']}"
            share.setdefault(url, {"date": e["date"], "time": e["time"], "reel_url": url, "shared": bool(e.get("shared"))})
    lst = sorted(share.values(), key=lambda s: (s["date"], s["time"]))
    if not dry:
        SHARE.write_text(json.dumps(lst, ensure_ascii=False, indent=1) + "\n")
        if changed:
            # 書く直前に読み直し、こちらが付けた印だけを足す（他の担当が足した枠を消さない）。読めなければ書かない
            cur = media.read_ledger(PLAN_DROPBOX)
            if not isinstance(cur, list) or not cur:
                sys.exit("⚠ 予定表を書く直前に読めなかったので、印を書かずに止める")
            mine = {(e["date"], e["time"], e["yt"]): e for e in plan}
            for e in cur:
                m = mine.get((e["date"], e["time"], e["yt"]))
                if m:
                    for f in ("fb_video", "threads", "still", "still_failed"):
                        if m.get(f) and not e.get(f):
                            e[f] = m[f]
            media.write_json(PLAN_DROPBOX, cur)

    print(f"シェア用の一覧 {len(lst)} 件（未シェア {sum(not s['shared'] for s in lst)}）")


if __name__ == "__main__":
    main()
