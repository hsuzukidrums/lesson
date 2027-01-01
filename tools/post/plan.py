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
    now = t.isoformat(timespec="minutes")[:16]

    def put(sns, date, time, state, kind="", title="", file="", no=""):
        if date and time:
            old = rows.get((sns, date, time), {})  # 先に分かっていた題名・動画・番号は、あとの空欄で消さない（同じ動画を二重に使わないため）
            rows[(sns, date, time)] = {"date": date, "time": time, "sns": sns, "kind": kind or kind_of(sns, time[:2]), "state": state,
                                       "title": title or old.get("title", ""), "file": file or old.get("file", ""), "no": no or old.get("no", "")}

    for sns in ("youtube", "tiktok"):
        for x in (lists or {}).get(sns) or []:
            at = str(x.get("at", ""))
            if x.get("ok", True):
                put(sns, at[:10], at[11:16], "OK済み", title=str(x.get("title") or ""), file=str(x.get("file") or ""), no=str(x.get("no") or ""))
    for x in yt_plan or []:
        at = str(x.get("at", ""))
        put("youtube", at[:10], at[11:16], "予約済み", title=titles.get(str(x.get("id")), ""))
    for e in fb_plan or []:
        d, tm = str(e.get("date", "")), str(e.get("time", ""))
        for sns in ("facebook", "threads"):
            out = (e.get("fb_video") or e.get("fb_post")) if sns == "facebook" else e.get("threads")  # 予定表に残る「出した」の印
            put(sns, d, tm, "公開済み" if out and f"{d}T{tm}" < now else "OK済み", title=e.get("title", ""))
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
        if col.startswith("ig") and not any(k[:2] == ("instagram", d) and k[2][:2] == col[2:] for k in rows):
            put("instagram", d, col[2:] + ":00", "OK済み")
    # FB・Threadsは「出した」の印か記録があるものだけ公開済みにする（失敗した分を公開済みと書かない）
    for r in rows.values():
        if r["sns"] in ("youtube", "tiktok") and f"{r['date']}T{r['time']}" < now:
            r["state"] = "公開済み"
    lo, hi = str(t.date() - dt.timedelta(days=3)), str(t.date() + dt.timedelta(days=65))
    items = sorted((r for r in rows.values() if lo <= r["date"] <= hi), key=lambda r: (r["date"], r["time"], r["sns"]))
    return {"made_at": t.isoformat(timespec="seconds"), "from": lo, "to": hi, "items": items, "closed": []}
