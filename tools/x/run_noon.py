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
import dbx_ledger
old = None if dry else dbx_ledger.seen(day + "-noon")
if old:  # gitの記録の保存に失敗していた：記録を作り直すだけ（返信は出し直さない）
    json.dump({"id": old["id"], "url": f"https://x.com/hsuzukidrums/status/{old['id']}", "day": day}, open(os.path.join(d, "posted.json"), "w"))
    print(f"{day} 昼: 投稿済み（Dropboxの記録）"); sys.exit(0)
text = open(os.path.join(d, "text.txt"), encoding="utf-8").read()
rp = os.path.join(d, "reply.txt")
reply = open(rp, encoding="utf-8").read() if os.path.exists(rp) else None
print(f"文字数 {base.weighted_len(text)}/280", "（返信あり）" if reply else "")
if dry: print("dry-run: 送信していません"); sys.exit(0)
try:
    tid = base.post(text)
except Exception as ex:  # 出せなかったことをPに知らせてから落とす（402は買い足しが要る。鈴木さんの判断）
    try:
        with open(os.path.join(ROOT, "post-queue", "alerts.md"), "a", encoding="utf-8") as af:
            af.write(f"- {datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))):%m/%d %H:%M} x-archive {day} 昼：本人Xの告知が出せませんでした" + ("（Xの利用残高が切れています。買い足しは鈴木さんの判断です）" if __import__("re").search(r"(error|HTTP|status)\D{0,3}402|402 Payment|credits? (are )?depleted", str(ex), __import__("re").I) else "") + "\n")
    except OSError:
        pass
    raise
out = {"id": tid, "url": f"https://x.com/hsuzukidrums/status/{tid}", "day": day}
json.dump(out, open(os.path.join(d, "posted.json"), "w"))   # 返信に失敗しても二度出さない
dbx_ledger.record(day + "-noon", tid)
if reply: out["reply_id"] = base.post(reply, reply_to=tid); json.dump(out, open(os.path.join(d, "posted.json"), "w"))
print(tid)
