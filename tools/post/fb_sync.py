#!/usr/bin/env python3
"""FB・Threads 1日3本（9:00/12:00/19:00）の予定表から、予約・アップ係の投稿を作る。

予定表：post-queue/fb_threads.json（もとは facebook/daily/queue.json。鈴木さんOK済み 12/10「1日3本」）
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
PLAN = Q / "fb_threads.json"
SHARE = Q / "fb_share.json"
JST = dt.timezone(dt.timedelta(hours=9))
OK = "鈴木さんOK済み（FB・Threads 1日3本 12/10「ok」×2。文は予定表 fb_threads.json のまま）"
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
    with tempfile.TemporaryDirectory() as d:
        v = media.download(video, os.path.join(d, "v"))
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", v],
                                   capture_output=True, text=True, check=True).stdout.strip())
        jpg = os.path.join(d, "s.jpg")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{dur * 0.4:.2f}", "-i", v, "-frames:v", "1", "-q:v", "2", jpg], check=True)
        path = f"/sns_queue/threads_{yt}.jpg"
        media.upload(path, open(jpg, "rb").read())
        return path


def main():
    dry = "--dry-run" in sys.argv
    import media
    plan = json.loads(PLAN.read_text())
    today = dt.datetime.now(JST).strftime("%Y-%m-%d")
    changed = False
    for e in plan:
        if e["date"] < today:
            continue
        at = f"{e['date']}T{e['time']}"
        video = None
        if not e.get("fb_video") and not made(e, "facebook"):
            video, keep = find_video(media, e)
            if video:
                write(item_path(e, "facebook"), {"platform": "facebook", "kind": "video", "at": at, "text": e["text"],
                                                 "media": video, "keep": keep, "ok": OK, "yt": e["yt"]}, dry)
        if not e.get("threads") and not made(e, "threads"):
            still = e.get("still")
            if not (still and media.exists(still)):
                still = None
                video = video or find_video(media, e)[0]
                if video and not dry:
                    still = make_still(media, video, e["yt"])
                    e["still"] = still
                    changed = True
            if still:
                write(item_path(e, "threads"), {"platform": "threads", "kind": "image", "at": at, "text": e["text"],
                                                "media": still, "ok": OK, "yt": e["yt"]}, dry)
            elif dry:
                print(f"{at} Threads：静止画も動画もまだない（{e['yt']}）")
    # シェア用の一覧（前に予約した分と、アプリが出した分）
    share = {s["reel_url"]: s for s in (json.loads(SHARE.read_text()) if SHARE.exists() else [])}
    for e in plan:
        vid = e.get("fb_video")
        p = Q / "done" / item_path(e, "facebook").name
        if not vid and p.exists():
            r = json.loads(p.read_text()).get("result") or {}
            vid = r.get("status") == "posted" and r.get("id")
        if vid:
            url = f"https://www.facebook.com/reel/{vid}"
            share.setdefault(url, {"date": e["date"], "time": e["time"], "reel_url": url, "shared": bool(e.get("shared"))})
    lst = sorted(share.values(), key=lambda s: (s["date"], s["time"]))
    if not dry:
        SHARE.write_text(json.dumps(lst, ensure_ascii=False, indent=1) + "\n")
        if changed:
            PLAN.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n")
    print(f"シェア用の一覧 {len(lst)} 件（未シェア {sum(not s['shared'] for s in lst)}）")


if __name__ == "__main__":
    main()
