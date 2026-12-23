#!/usr/bin/env python3
"""Claudeの新しいモデルが公式の一覧に出たら、post-queue/alerts.md に1行書く（Claudeは使わない）。

  python3 tools/announce/model_watch.py            見て、新しいモデルがあれば知らせて覚える
  python3 tools/announce/model_watch.py --dry-run  見るだけ（何も書かない）

見るのは Anthropic の公式ドキュメントのモデル一覧。知っているモデルは announce/models.json。
3回続けて読めないときは、そのことを一度だけ知らせる。
"""
import datetime as dt
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE = os.path.join(ROOT, "announce", "models.json")
ALERTS = os.path.join(ROOT, "post-queue", "alerts.md")
URL = "https://platform.claude.com/docs/en/models/overview.md"
PAGE = "https://platform.claude.com/docs/en/models/overview"
# claude-opus-5-6 のような名前。末尾の日付（-20251001）は同じモデルとして扱う
MODEL = re.compile(r"(?<![a-z0-9])claude-([a-z]+)-(\d{1,2})(?:-(\d{1,2}))?(?![0-9a-z])")
MAX_FAILS = 3


def find(text):
    out = set()
    for name, major, minor in MODEL.findall(text):
        out.add(f"claude-{name}-{major}" + (f"-{minor}" if minor else ""))
    return out


def nice(mid):
    _, name, *ver = mid.split("-")
    return f"Claude {name.capitalize()} {'.'.join(ver)}"


def fetch():
    req = urllib.request.Request(URL, headers={"User-Agent": "model-watch"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def check(state, text):
    """(知らせる文のリスト, 新しい状態) を返す。text が None なら読めなかった。"""
    known = set(state.get("known", []))
    found = find(text) if text is not None else set()
    if not found:  # モデル名が1つも読めなければ、ページの形が変わったとみなす
        fails = state.get("fails", 0) + 1
        msg = []
        if fails == MAX_FAILS:
            msg.append(f"新しいモデルの確認が{MAX_FAILS}日続けてできていません（公式の一覧が読めないか、形が変わりました）。直しが必要です")
        return msg, {**state, "fails": fails}
    new = sorted(found - known)
    msg = []
    if new:
        msg.append(f"新しいClaudeのモデルが公式の一覧に出ました：{'、'.join(nice(m) for m in new)}。{PAGE}")
    return msg, {"known": sorted(known | found), "fails": 0}


def main():
    dry = "--dry-run" in sys.argv
    with open(STATE, encoding="utf-8") as f:
        state = json.load(f)
    try:
        text = fetch()
    except Exception as e:  # noqa: BLE001
        print(f"読めませんでした：{e}")
        text = None
    msgs, new_state = check(state, text)
    print(f"一覧のモデル {len(find(text or ''))}件 / 知らせ {len(msgs)}件")
    for m in msgs:
        print(m)
    if dry:
        return
    if msgs:
        now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
        os.makedirs(os.path.dirname(ALERTS), exist_ok=True)
        with open(ALERTS, "a", encoding="utf-8") as f:
            for m in msgs:
                f.write(f"- {now:%m/%d %H:%M} model-watch：{m}\n")
    if new_state != state:
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(new_state, f, ensure_ascii=False, indent=1)
            f.write("\n")


if __name__ == "__main__":
    main()
