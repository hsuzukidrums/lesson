"""本人Xの自動投稿：送る前に印を置き、出ていないと分かったときだけ外す。印が残っていたら予備の時刻は送らない。"""
import datetime as dt
import os
import re
import sys

import dbx_ledger

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
JST = dt.timezone(dt.timedelta(hours=9))


def alert(mark, msg):
    """alerts.md に同じ印（mark）の行は1回だけ書く。"""
    ap = os.path.join(ROOT, "post-queue", "alerts.md")
    try:
        if os.path.exists(ap) and f"{mark}：" in open(ap, encoding="utf-8").read():
            return
        with open(ap, "a", encoding="utf-8") as f:
            f.write(f"- {dt.datetime.now(JST):%m/%d %H:%M} {mark}：{msg}\n")
    except OSError:
        pass


def ng(day, kind, text, reply=None):
    """出す前の決まりの点検（名前・過ぎたライブ・曜日・ドリンクなど）。合わない点の一覧。"""
    sys.path.insert(0, os.path.join(ROOT, "tools", "post"))
    import rules
    it = {"platform": "x", "kind": kind, "at": f"{day}T12:12", "ok": "x-queue", "text": text}
    if reply:
        it["reply"] = reply  # 長さは本文だけ、名前などの点検は返信も見る
    if kind == "video":
        it["media"] = "video.mp4"
    return rules.check(it)


def pending(folder, key):
    return os.path.exists(os.path.join(folder, "sending.json")) or bool((dbx_ledger.seen(key) or {}).get("state") == "sending")


def start(folder, key):
    with open(os.path.join(folder, "sending.json"), "w") as f:
        f.write('{"state": "sending"}\n')
    dbx_ledger.start(key)


def drop(folder):
    try:
        os.remove(os.path.join(folder, "sending.json"))
    except OSError:
        pass


def clear(folder, key):
    drop(folder)
    dbx_ledger.clear(key)


def balance(msg):
    if re.search(r"(error|HTTP|status)\D{0,3}402|402 Payment|credits? (are )?depleted", msg, re.I):
        return "（Xの利用残高が切れています。買い足しは鈴木さんの判断です）"
    return ""
