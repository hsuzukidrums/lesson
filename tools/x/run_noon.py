#!/usr/bin/env python3
"""x-queue/<日付>-noon/ の text.txt（と、あれば reply.txt）を本人Xに1回だけ投稿する（昼の告知、文だけ）。
reply.txt があれば、投稿のあとに自分の投稿への返信として出す（リンクは本文に入れず返信に置く決まり）。
投稿したら posted.json を置き、二度出さない。"""
import datetime, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools/x"))
import post_suzuki_x as base, urllib.error
dry = "--dry-run" in sys.argv
if dry:
    try: print("鍵OK: @" + base.get_json("https://api.x.com/2/users/me", {})["data"]["username"])
    except urllib.error.HTTPError as e: sys.exit(f"鍵NG: HTTP {e.code}")
day = os.environ.get("QUEUE_DAY") or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%Y-%m-%d")
import glob
if glob.glob(os.path.join(ROOT, "post-queue", "items", f"{day}_x_announce*.json")) or glob.glob(os.path.join(ROOT, "post-queue", "done", f"{day}_x_announce*.json")):
    print(f"{day} 昼: 予約・アップ係の告知がある（1日1本の決まり）。こちらは出さない"); sys.exit(0)
d = os.path.join(ROOT, "x-queue", day + "-noon")
if not os.path.isdir(d): print(f"{day} 昼: 予定なし"); sys.exit(0)
if os.path.exists(os.path.join(d, "posted.json")): print(f"{day} 昼: 投稿済み"); sys.exit(0)
import dbx_ledger, sendmark
old = None if dry else dbx_ledger.seen(day + "-noon")
if old and old.get("id"):  # gitの記録の保存に失敗していた：記録を作り直すだけ（返信は出し直さない）
    json.dump({"id": old["id"], "url": f"https://x.com/hsuzukidrums/status/{old['id']}", "day": day}, open(os.path.join(d, "posted.json"), "w"))
    print(f"{day} 昼: 投稿済み（Dropboxの記録）"); sys.exit(0)
text = open(os.path.join(d, "text.txt"), encoding="utf-8").read()
rp = os.path.join(d, "reply.txt")
reply = open(rp, encoding="utf-8").read() if os.path.exists(rp) else None
print(f"文字数 {base.weighted_len(text)}/280", "（返信あり）" if reply else "")
if dry: print("dry-run: 送信していません"); sys.exit(0)
import re
key = day + "-noon"
if sendmark.pending(d, key):
    print(f"{day} 昼: 送信の途中の印がある。もう一度は出さない")
    sendmark.alert(f"x-archive {day} 昼（確認）", "本人Xの告知は出たかもしれません。Xで確かめてください（二重になるので自動では出し直しません）")
    sys.exit(0)
errs = sendmark.ng(day, "text", text, reply)
if errs:
    sendmark.alert(f"x-archive {day} 昼（点検）", "本人Xの告知の文が決まりに合わないので出していません：" + " / ".join(errs)[:200])
    sys.exit("出していません: " + " / ".join(errs))
if not sendmark.start(d, key, "08:40"):
    sys.exit("Dropboxに印を書けないので、この回は送りません")
try:
    tid = base.post(text)
except (Exception, SystemExit) as ex:  # 出せなかったことをPに知らせてから落とす（402は買い足しが要る。鈴木さんの判断）
    m = str(ex)
    if re.match(r"X API error 4\d\d", m) or m.startswith("長すぎ") or "鍵が未設定" in m:
        sendmark.clear(d, key)
        sendmark.alert(f"x-archive {day} 昼", "本人Xの告知が出せませんでした" + sendmark.balance(m))
    else:
        sendmark.alert(f"x-archive {day} 昼（確認）", "本人Xの告知は出たかもしれません。Xで確かめてください（二重になるので自動では出し直しません）")
    raise
out = {"id": tid, "url": f"https://x.com/hsuzukidrums/status/{tid}", "day": day}
json.dump(out, open(os.path.join(d, "posted.json"), "w"))   # 返信に失敗しても二度出さない
sendmark.drop(d)
dbx_ledger.record(key, tid)
if reply:
    try:
        out["reply_id"] = base.post(reply, reply_to=tid); json.dump(out, open(os.path.join(d, "posted.json"), "w"))
    except (Exception, SystemExit):
        sendmark.alert(f"x-archive {day} 昼（返信）", "本体は出ていますが、返信（リンク）が出たか確かめてください")
print(tid)
