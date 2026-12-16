#!/usr/bin/env python3
"""鈴木さんがOKした告知の下書きを予約に移す（P・担当スレッドが使う。OKの記録がないと移さない）。
  python3 tools/announce/approve.py 2026-12-16 --ok "鈴木さんOK 12/16 8:30 cmsg_..."
  直しが入ったとき: --text-file 直した本文.txt  時刻を変えるとき: --at 12:43
移したあと GitHub に保存すれば、post-queue の係が時刻に本人Xへ出し、リンクは返信に置く。"""
import argparse, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "post"))
import rules  # noqa: E402

a = argparse.ArgumentParser()
a.add_argument("day")
a.add_argument("--ok", required=True)
a.add_argument("--text-file")
a.add_argument("--at", help="HH:MM（昼12時台）")
o = a.parse_args()
src = os.path.join(ROOT, "post-queue", "drafts", f"{o.day}_x_announce.json")
it = json.load(open(src, encoding="utf-8"))
if it.get("none"):
    sys.exit(f"{o.day} は下書きなし: {it['none']}")
if o.text_file:
    it["text"] = open(o.text_file, encoding="utf-8").read().rstrip("\n")
if o.at:
    it["at"] = f"{o.day}T{o.at}"
it["ok"] = o.ok
for k in ("missing", "check_errors"):
    it.pop(k, None)
errs = rules.check(it)
if errs:
    sys.exit("点検で止めた: " + " / ".join(errs))
dst = os.path.join(ROOT, "post-queue", "items", f"{o.day}_x_announce.json")
json.dump(it, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
with open(os.path.join(ROOT, "announce", "history.jsonl"), "a", encoding="utf-8") as h:
    h.write(json.dumps({"day": o.day, "gig": it["gig"], "prefix": it.get("prefix", "")}, ensure_ascii=False) + "\n")
os.remove(src)
print(f"予約に移した: {dst}（{it['at']}）")
