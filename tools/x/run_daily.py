#!/usr/bin/env python3
"""x-queue/<今日の日本の日付>/ の video.mp4 と text.txt を本人Xに1回だけ投稿する。
鈴木さんがOKを出した（YouTubeショートOK済みの）素材だけを x-queue に置くこと。
投稿したら posted.json を置き、同じ日に二度出さない。今日の分がなければ何もしない。"""
import datetime, json, os, re, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
dry = "--dry-run" in sys.argv
if dry:  # 鍵が今も通るかを読み取りだけで確かめる（投稿はしない）
    sys.path.insert(0, os.path.join(ROOT, "tools/x"))
    import post_suzuki_x as base, urllib.error
    try: print("鍵OK: @" + base.get_json("https://api.x.com/2/users/me", {})["data"]["username"])
    except urllib.error.HTTPError as e: sys.exit(f"鍵NG: HTTP {e.code}")
day = os.environ.get("QUEUE_DAY") or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%Y-%m-%d")
d = os.path.join(ROOT, "x-queue", day)
if not os.path.isdir(d): print(f"{day}: 予定なし"); sys.exit(0)
if os.path.exists(os.path.join(d, "posted.json")): print(f"{day}: 投稿済み"); sys.exit(0)
sys.path.insert(0, os.path.join(ROOT, "tools/x"))
import dbx_ledger, sendmark
old = None if dry else dbx_ledger.seen(day)
if old and old.get("id"):  # gitの記録の保存に失敗していた：記録を作り直すだけ
    json.dump({"id": old["id"], "url": f"https://x.com/hsuzukidrums/status/{old['id']}", "day": day}, open(os.path.join(d, "posted.json"), "w"))
    print(f"{day}: 投稿済み（Dropboxの記録）"); sys.exit(0)
if not dry and sendmark.pending(d, day):  # 前の回が送ったかもしれない：もう送らない
    print(f"{day}: 送信の途中の印がある。もう一度は出さない")
    sendmark.alert(f"x-archive {day}（確認）", "本人Xの動画は出たかもしれません。Xで確かめてください（二重になるので自動では出し直しません）")
    sys.exit(0)
text = open(os.path.join(d, "text.txt"), encoding="utf-8").read()
errs = sendmark.ng(day, "video", text)
if errs:
    sendmark.alert(f"x-archive {day}（点検）", "本人Xの動画の文が決まりに合わないので出していません：" + " / ".join(errs)[:200])
    sys.exit("出していません: " + " / ".join(errs))
cmd = [sys.executable, "-I", os.path.join(ROOT, "tools/x/post_suzuki_x_video.py"), "--dry-run" if dry else "--post", os.path.join(d, "video.mp4"), text]
if not dry and not sendmark.start(d, day, "13:00"):
    sys.exit("Dropboxに印を書けないので、この回は送りません")
try:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1200)
except subprocess.TimeoutExpired:
    sendmark.alert(f"x-archive {day}（確認）", "本人Xの動画は出たかもしれません。Xで確かめてください（二重になるので自動では出し直しません）")
    sys.exit(1)
print(r.stdout, r.stderr)
if r.returncode != 0:
    out = r.stderr + r.stdout
    if re.search(r"^(NOTSENT|REJECTED)$", r.stderr, re.M):  # 出ていないと分かる：予備の時刻でやり直せる
        if not dry:
            sendmark.clear(d, day)
        sendmark.alert(f"x-archive {day}", "本人Xの動画が出せませんでした" + sendmark.balance(out))
    else:
        sendmark.alert(f"x-archive {day}（確認）", "本人Xの動画は出たかもしれません。Xで確かめてください（二重になるので自動では出し直しません）")
    sys.exit(r.returncode)
if not dry:
    tid = r.stdout.strip().splitlines()[-1]
    json.dump({"id": tid, "url": f"https://x.com/hsuzukidrums/status/{tid}", "day": day}, open(os.path.join(d, "posted.json"), "w"))
    sendmark.drop(d)
    dbx_ledger.record(day, tid)
