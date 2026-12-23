#!/usr/bin/env python3
"""MacのClaude Codeの記録を見て、使わないと決めたモデルが使われていたら知らせる（Claudeは使わない）。

整理係が毎朝4:30に一緒に動かす。見るのは ~/.claude/projects の記録（読むだけ）。
前に見た時より後に使われた分だけを、Macの通知と ~/Library/Logs/モデル見張り.log に出す。
  python3 model_usage.py            見て知らせる
  python3 model_usage.py --dry-run  見るだけ（何も書かない・通知しない）
クラウドのスレッドはこの記録に残らないので、ここでは分からない。
"""
import datetime as dt
import glob
import json
import os
import subprocess
import sys

# 使わないモデル（鈴木さんの決定）。名前の頭で見る
BANNED = ("claude-fable", "claude-opus-5-5", "claude-sonnet-5-5")
JST = dt.timezone(dt.timedelta(hours=9))


def nice(model):
    p = model.split("-")[1:]
    ver = [x for x in p[1:] if x.isdigit() and len(x) < 3]
    return f"{p[0].capitalize()} {'.'.join(ver)}".strip()


def parse_time(s):
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return None


def first_words(path):
    """その作業の最初のお願い文（どの作業か分かるように、頭の30字だけ）。"""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("type") != "user" or d.get("isMeta"):
                    continue
                c = (d.get("message") or {}).get("content")
                if isinstance(c, list):
                    c = " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
                c = " ".join(str(c or "").split())
                if c and not c.startswith("<"):
                    return c[:30]
    except Exception:  # noqa: BLE001  記録の形がおかしくても、知らせは出す
        pass
    return ""


def scan(root, since):
    """since より後に使わないモデルが動いた記録を {(ファイル, モデル): (最初の時刻, フォルダ)} で返す。"""
    hits = {}
    for path in glob.glob(os.path.join(root, "**", "*.jsonl"), recursive=True):
        try:
            if os.path.getmtime(path) <= since:
                continue
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if '"model"' not in line:
                        continue
                    try:
                        d = json.loads(line)
                        model = d["message"]["model"]
                        t = parse_time(d.get("timestamp"))
                    except (ValueError, KeyError, TypeError):
                        continue
                    if not isinstance(model, str) or not model.startswith(BANNED) or t is None or t <= since:
                        continue
                    key = (path, model)
                    if key not in hits or t < hits[key][0]:
                        hits[key] = (t, os.path.basename(str(d.get("cwd") or "").rstrip("/")))
        except OSError:
            continue
    return hits


def main():
    dry = "--dry-run" in sys.argv
    home = os.path.expanduser("~")
    state = os.path.join(home, "Library", "Application Support", "model-watch", "last.txt")
    log = os.path.join(home, "Library", "Logs", "モデル見張り.log")
    now = dt.datetime.now().timestamp()
    try:
        since = float(open(state).read())
    except (OSError, ValueError):
        since = now - 86400  # 初回は直近1日だけ
    hits = scan(os.path.join(home, ".claude", "projects"), since)
    lines = []
    for (path, model), (t, folder) in sorted(hits.items(), key=lambda x: x[1][0]):
        what = "・".join(x for x in (folder, first_words(path)) if x) or os.path.basename(path)
        lines.append(f"{dt.datetime.fromtimestamp(t, JST):%m/%d %H:%M} {nice(model)} が使われました（{what}）")
    stamp = f"{dt.datetime.now(JST):%Y-%m-%d %H:%M}"
    print("\n".join(lines) or f"{stamp} 使わないと決めたモデルは使われていません")
    if dry:
        return
    os.makedirs(os.path.dirname(log), exist_ok=True)
    old = []
    try:
        old = open(log, encoding="utf-8").read().splitlines()
    except OSError:
        pass
    new = [f"{stamp} {x}" for x in lines] or [f"{stamp} 問題なし"]
    with open(log, "w", encoding="utf-8") as f:
        f.write("\n".join((old + new)[-200:]) + "\n")
    if lines and sys.platform == "darwin":
        msg = lines[0] + (f" ほか{len(lines) - 1}件" if len(lines) > 1 else "")
        # 文は引数で渡す（中身がスクリプトとして動かないように）
        subprocess.run(["/usr/bin/osascript", "-e", "on run argv",
                        "-e", 'display notification (item 1 of argv) with title "モデルの見張り"',
                        "-e", "end run", msg], timeout=30, check=False)
    os.makedirs(os.path.dirname(state), exist_ok=True)
    with open(state, "w") as f:
        f.write(str(now))


if __name__ == "__main__":
    main()
