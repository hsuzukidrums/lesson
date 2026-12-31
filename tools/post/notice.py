#!/usr/bin/env python3
"""Claudeなしの知らせ：鈴木さんの操作が要る失敗だけを GitHub の「お知らせ」にまとめる（担当者にメールが届く）。
21時半以降に、まだ送っていない前の日と今日の分を1通。そのあとに出た分や、夜に一度も動かなかった日の分は、翌朝にまとめて送る。
alerts.md と done を読むだけで、投稿も変更もしない。置き場は公開なので、本文は予約の名前と決まった言い方の理由だけ（エラー文は写さない）。"""
import datetime as dt
import hashlib
import json
import os
import re
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
QUEUE = os.path.join(ROOT, "post-queue")
ALERTS = os.path.join(QUEUE, "alerts.md")
SENT = "notice_sent.txt"  # 送った知らせの印（alerts.md と同じ場所）
JST = dt.timezone(dt.timedelta(hours=9))
# 上から順に、最初に合ったものを使う。合わない知らせ（足りない日の予告・翌日の準備など）は入れない
REASONS = [
    ("残高", "Xの利用残高が切れています（買い足しは鈴木さんの判断です）"),
    ("返信", "本体は出ましたが、返信（リンク）を確かめてください"),
    ("出たかもしれません|出たか分からない|途中で止まりました", "出たかもしれません。SNSで確かめてください"),
    ("【急ぎ】", "Dropboxがいっぱいに近く、投稿が止まるおそれがあります"),
    ("鍵が未登録", "鍵が未登録なので出していません"),
    ("ページで確かめて", "FBの動画を、ページで確かめてください"),
    ("出ていません|出ません|出しません|出していません|出せませんでした|まだ出ていない|出した記録がない|OK待ちのままで", "出ていません"),
    ("失敗しました", "自動の作業が失敗しました。今日の投稿が作られていないかもしれません"),
]
LINE = re.compile(r"^- (\d\d/\d\d) \d\d:\d\d (.+)$")
# 定期の作業が落ちた行（alert-on-failure.yml が書く）。投稿に関わる作業だけ入れる
FAILED = re.compile(r"^- (\d\d/\d\d) 失敗：((?:予約・アップ係|告知係|本人X ライブ映像).*)（\d\d:\d\d）$")


def parts(body):
    """知らせ1行を (名前, 中身) に分ける。「今日の確かめ」は項目ごと。"""
    m = re.match(r"^(今日の確かめ)：[^：]*：(.*)$", body)
    items = m.group(2).split("／") if m else [body]
    for x in items:
        name, _, rest = x.partition("：")
        yield name.strip(), rest or name


def posted(name):
    try:
        with open(os.path.join(QUEUE, "done", name), encoding="utf-8") as f:
            return (json.load(f).get("result") or {}).get("status") == "posted"
    except (OSError, ValueError, AttributeError):
        return False


def pick(text, days, sent):
    """days（MM/DD）の行のうち、操作が要り、まだ送っていないもの。[(印, 文)]"""
    out, seen = [], set()
    for line in text.split("\n"):
        m, f = LINE.match(line), FAILED.match(line)
        if f:
            items = [(f.group(2), "失敗しました")]
        elif m and "鈴木さんの操作：なし" not in m.group(2):  # 担当が直すものは送らない
            items = parts(m.group(2))
        else:
            continue
        m = f or m
        if m.group(1) not in days:
            continue
        for name, rest in items:
            reason = next((r for pat, r in REASONS if re.search(pat, rest)), None)
            if not reason:
                continue
            key = hashlib.sha1(f"{m.group(1)}|{name}|{reason}".encode()).hexdigest()[:16]
            if key in sent or key in seen:
                continue
            if name.endswith(".json") and not reason.startswith("本体") and posted(name):
                continue  # あとで出ていた
            seen.add(key)
            shown = "投稿の見張り" if name.startswith("watch|") else name[:80]
            out.append((key, f"{m.group(1)} {shown}：{reason}"))
    return out


def api(method, path, body=None):
    req = urllib.request.Request("https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"] + path,
                                 json.dumps(body).encode() if body else None, method=method,
                                 headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"], "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main(now=None, call=api):
    now = now or dt.datetime.now(JST)
    night = (now.hour, now.minute) >= (21, 30)
    if not night and not 7 <= now.hour < 12:  # 夜中には送らない
        return "まだ"
    store = os.path.join(os.path.dirname(ALERTS), SENT)

    def read(p):
        try:
            with open(p, encoding="utf-8") as f:
                return f.read()
        except OSError:
            return ""
    text, sent = read(ALERTS), set(read(store).split("\n"))
    today, yday = f"{now:%m/%d}", f"{now - dt.timedelta(days=1):%m/%d}"
    found = pick(text, {yday, today}, sent)
    if not night and not any(l.startswith(yday) for _, l in found):
        return "知らせなし"  # 朝は、前の日の送り残しがあるときだけ
    if not found:
        return "知らせなし"
    title = f"お知らせ {now:%Y-%m-%d} {'夜' if night else '朝'}：確かめてほしい投稿があります"
    if any(i.get("title") == title for i in call("GET", "/issues?state=all&per_page=30")):
        return "送信済み"
    body = "次の投稿を確かめてください。\n\n" + "\n".join(f"- {l}" for _, l in found[:30]) + "\n\n（自動の知らせです。見たら閉じて大丈夫です）"
    call("POST", "/issues", {"title": title, "body": body, "assignees": [os.environ["GITHUB_REPOSITORY"].split("/")[0]]})
    with open(store, "a", encoding="utf-8") as f:
        f.write("".join(k + "\n" for k, _ in found[:30]))
    return f"送った（{len(found[:30])}件）"


if __name__ == "__main__":
    print("知らせ:", main())
