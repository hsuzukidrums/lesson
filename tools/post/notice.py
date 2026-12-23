#!/usr/bin/env python3
"""Claudeなしの知らせ：鈴木さんの操作が要る失敗だけを、21時半以降に1日1通の GitHub の「お知らせ」にまとめる（メールで届く）。
alerts.md（今日の行）を読むだけ。投稿も変更もしない。置き場は公開なので、本文は予約の名前と理由だけ。"""
import datetime as dt
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ALERTS = os.path.join(ROOT, "post-queue", "alerts.md")
JST = dt.timezone(dt.timedelta(hours=9))
# 鈴木さんの操作が要るものだけ（足りない日の予告・翌日の準備・古いライブ情報は入れない）
NEED = re.compile(r"出ていないもの|出せませんでした|ページで確かめて|出ていません|出していません|出たかもしれません|出たか分からない|返信.{0,12}(出ていない|確かめて)|途中で止まりました|鍵が未登録|残高が切れて|【急ぎ】|失敗しました")


def pick(text, today):
    """今日（MM/DD）の行のうち、操作が要るもの。"""
    head = f"- {today:%m/%d} "
    return [l[2:] for l in text.split("\n") if l.startswith(head) and NEED.search(l)]


def api(method, path, body=None):
    req = urllib.request.Request("https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"] + path,
                                 json.dumps(body).encode() if body else None, method=method,
                                 headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"], "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main(now=None, call=api):
    now = now or dt.datetime.now(JST)
    if (now.hour, now.minute) < (21, 30):
        return "まだ"
    try:
        lines = pick(open(ALERTS, encoding="utf-8").read(), now)
    except OSError:
        return "知らせなし"
    if not lines:
        return "知らせなし"
    title = f"お知らせ {now:%Y-%m-%d}：確かめてほしい投稿があります"
    if any(i.get("title") == title for i in call("GET", "/issues?state=all&per_page=30")):
        return "送信済み"
    body = "次の投稿を確かめてください。\n\n" + "\n".join(f"- {l[:200]}" for l in lines[:20]) + "\n\n（自動の知らせです。見たら閉じて大丈夫です）"
    call("POST", "/issues", {"title": title, "body": body, "assignees": [os.environ["GITHUB_REPOSITORY"].split("/")[0]]})
    return f"送った（{len(lines)}行）"


if __name__ == "__main__":
    print("知らせ:", main())
