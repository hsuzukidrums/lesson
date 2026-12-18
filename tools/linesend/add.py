#!/usr/bin/env python3
"""生徒さんへのLINE送信の依頼を置く（送るのはMacのアプリ。このプログラムは送らない）。

鈴木さんがOKした文面と送り先だけを Dropbox /line_send/queue/<id>.json に置く（共有リンクなし）。
Macの「LINE送信」（LINEチェックと同じ、名前に許可が付く小さなアプリ）が数分おきに見て、
1件ずつ、送り先のトークの名前が完全に一致したときだけ全文を入力欄に入れて1回送信し、
結果を /line_send/done/<id>.json に書く。名前が合わない・見つからない・許可がないときは送らず止まり、done に理由を書く。
生徒さんの名前が入るので、公開のリポジトリには置かない。

  python3 tools/linesend/add.py --to "トークの表示名" --text-file 文面.txt --ok "鈴木さんOK 12/18 10:05 カード cmsg_..."
  python3 tools/linesend/add.py --status        # 置いた依頼と結果の一覧（本文は出さない）

OK の記録（--ok）がないものは置かない。文面は lessons/LINE定型文_スタジオ予約連絡.md などの決まりに合うものを、
鈴木さんに見せてOKをもらった全文そのまま。送り先を増やす・文面を変えるときは、もう一度OKを取る。
"""
import argparse
import hashlib
import datetime as dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/post"))
JST = dt.timezone(dt.timedelta(hours=9))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--to")
    ap.add_argument("--text-file")
    ap.add_argument("--ok")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    import media
    if a.status:
        for d in ("queue", "done"):
            r = media._rpc("files/list_folder", {"path": f"/line_send/{d}"}) if media.exists(f"/line_send/{d}") else {"entries": []}
            print(d, len(r["entries"]), "件")
        return
    if not (a.to and a.text_file and a.ok and a.ok.strip()):
        sys.exit("送り先（--to）・文面（--text-file）・OKの記録（--ok）が要ります。OKなしでは置きません")
    text = pathlib.Path(a.text_file).read_text().strip("\n")
    if not text:
        sys.exit("文面が空です")
    now = dt.datetime.now(JST)
    name = f"{now:%Y%m%d-%H%M%S}.json"
    h = hashlib.sha256((a.to + "\n" + text).encode()).hexdigest()  # OKした「送り先＋全文」の指紋。送る直前に照らす
    media.write_json(f"/line_send/queue/{name}", {"to": a.to, "text": text, "ok": a.ok, "sha256": h,
                                                  "made": now.isoformat(timespec="minutes")})
    print(f"置きました {name}（指紋 {h[:8]}。Macのアプリが送ります）")


if __name__ == "__main__":
    main()
