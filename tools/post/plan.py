#!/usr/bin/env python3
"""今入っている予定の全部を1件1行にする（AIは使わない・読むだけ）。動画編集アプリのOK待ちの表が Dropbox /post-bot/plan/yoyaku.json を読む。
形の正：/mnt/project-files/OK待ちの表_入力の形_0101.md の1。分からない欄は空にする（推測で埋めない）。OK待ちの枠は入れない（空きとして扱う）。"""
import datetime as dt

PATH = "/post-bot/plan/yoyaku.json"


def kind_of(sns, hh, content=""):
    if content == "live":
        return "live"
    if content == "talk":
        return "lesson"
    if sns in ("youtube", "tiktok", "facebook", "threads"):
        return "live" if hh == "12" else "lesson" if hh == "19" else "other"
    return "other"


def build(t, done, queued, yt_plan, lists, fb_plan, pending):
    titles = {str(e.get("yt")): e.get("title", "") for e in fb_plan or [] if e.get("yt")}
    rows = {}

    def put(sns, date, time, state, kind="", title="", file="", sub=""):
        if date and time:
            rows[(sns, date, time[:2], sub)] = {"date": date, "time": time, "sns": sns, "kind": kind or kind_of(sns, time[:2]),
                                                "state": state, "title": title, "file": file, "no": ""}

    for sns in ("youtube", "tiktok"):
        for x in (lists or {}).get(sns) or []:
            at = str(x.get("at", ""))
            if x.get("ok", True):
                put(sns, at[:10], at[11:16], "OK済み")
    for x in yt_plan or []:
        at = str(x.get("at", ""))
        put("youtube", at[:10], at[11:16], "予約済み", title=titles.get(str(x.get("id")), ""))
    for e in fb_plan or []:
        d, tm = str(e.get("date", "")), str(e.get("time", ""))
        for sns in ("facebook", "threads"):
            put(sns, d, tm, "OK済み", title=e.get("title", ""))
    for state, group in (("予約済み", queued), ("公開済み", done)):
        for it in group:
            at, sns, k = str(it.get("at", "")), it.get("platform"), it.get("kind")
            if sns not in ("instagram", "facebook", "threads", "x") or k == "story" or it.get("announce"):
                continue
            if state == "公開済み" and (it.get("result") or {}).get("status") != "posted":
                continue
            text = str(it.get("title") or it.get("caption") or it.get("text") or "").split("\n")[0]
            media = str(it.get("media", "")).rsplit("/", 1)[-1]
            put(sns, at[:10], at[11:16], state, kind_of(sns, at[11:13], it.get("content", "")), text, media)
    for p in pending or []:
        col, d = str(p.get("col", "")), str(p.get("date", ""))
        if col.startswith("ig") and ("instagram", d, col[2:], "") not in rows:
            put("instagram", d, col[2:] + ":00", "OK済み")
    now = t.isoformat(timespec="minutes")[:16]
    for r in rows.values():
        if r["sns"] in ("youtube", "tiktok", "facebook", "threads") and f"{r['date']}T{r['time']}" < now:
            r["state"] = "公開済み"
    lo, hi = str(t.date() - dt.timedelta(days=3)), str(t.date() + dt.timedelta(days=65))
    items = sorted((r for r in rows.values() if lo <= r["date"] <= hi), key=lambda r: (r["date"], r["time"], r["sns"]))
    return {"made_at": t.isoformat(timespec="seconds"), "from": lo, "to": hi, "items": items, "closed": []}
