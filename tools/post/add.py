#!/usr/bin/env python3
"""予約を1件置く（各スレッドのClaudeや人が使う）。置いて GitHub に保存すれば、時刻に自動で出る。
例:
  python3 tools/post/add.py --platform instagram --kind reel --at 2026-12-16T10:00 \
      --media /sns_queue/1216_xxx.mp4 --caption-file cap.txt --ok "鈴木さんOK 12/15 cmsg_..."
  python3 tools/post/add.py --platform x --kind text --at 2026-12-16T12:17 --text-file t.txt --reply-file r.txt --announce --ok "..."
置く前に決まりの点検をし、合わなければ置かない。"""
import argparse, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rules  # noqa: E402

a = argparse.ArgumentParser()
a.add_argument("--platform", required=True)
a.add_argument("--kind", required=True)
a.add_argument("--at", required=True, help="日本時間 YYYY-MM-DDTHH:MM")
a.add_argument("--media")
a.add_argument("--ok", required=True, help="鈴木さんのOKの記録（日付・メッセージidなど）")
for k in ("caption", "text", "reply", "title"):
    a.add_argument(f"--{k}")
    a.add_argument(f"--{k}-file")
a.add_argument("--link")
a.add_argument("--content", choices=["live", "talk"], help="動画の種類（talk はインスタと本人Xには出さない）")
a.add_argument("--announce", action="store_true", help="本人Xのライブ告知（朝8時台だけ可）")
a.add_argument("--memo", help="人が読むためのメモ（投稿には使わない）")
a.add_argument("--dir", help="置き場（ふだんは指定しない）")
o = a.parse_args()

it = {"platform": o.platform, "kind": o.kind, "at": o.at, "ok": o.ok}
for k in ("caption", "text", "reply", "title"):
    v, f = getattr(o, k), getattr(o, f"{k}_file")
    if f:
        v = open(f, encoding="utf-8").read().rstrip("\n")
    if v:
        it[k] = v
for k in ("media", "link", "memo", "content"):
    if getattr(o, k):
        it[k] = getattr(o, k)
if o.announce:
    it["announce"] = True
errs = rules.check(it)
if errs:
    sys.exit("置きませんでした: " + " / ".join(errs))
d = o.dir or os.path.join(os.path.dirname(os.path.dirname(HERE)), "post-queue", "items")
os.makedirs(d, exist_ok=True)
base = f"{o.at.replace(':', '').replace('T', '_')}_{o.platform}_{o.kind}"
path, n = os.path.join(d, base + ".json"), 2
while os.path.exists(path):
    path, n = os.path.join(d, f"{base}_{n}.json"), n + 1
with open(path, "w", encoding="utf-8") as f:
    json.dump(it, f, ensure_ascii=False, indent=1)
    f.write("\n")
print("置きました:", path)
