#!/usr/bin/env python3
"""「日付×出す先」の表を作る（AIは使わない・読むだけ・何も投稿しない）。watch.py が呼び、post-queue/yoyaku_hyo.md に書く。
鈴木さんの決まり（2027/1/1）：OKは動画1本につき1回で、その1回で出す先すべての予定に入れる。
YouTubeの枠（昼・夜）に対して、FB・Threads と TikTok の同じ日時が空いていれば「入っていない」として出す。
インスタ・本人Xはライブの動画だけで、どの動画が対応するかは予約の記録から分からないので、この突き合わせはしない。
post-queue/ok_pending.json … OK済みで予約前の分 [{"col": "ig22", "date": "2027-01-07"}]（予約すると「済」に変わる）"""
import datetime as dt

DAYS = 30
COLS = [("yt12", "YT昼"), ("yt19", "YT夜"), ("tt12", "TikTok昼"), ("tt19", "TikTok夜"), ("bili", "ビリ"),
        ("ig09", "インスタ9時"), ("ig12", "インスタ12時"), ("ig22", "インスタ22時"), ("x", "本人X"),
        ("fb09", "FB・Th 9時"), ("fb12", "FB・Th 12時"), ("fb19", "FB・Th 19時")]
LEGEND = ("済＝予約済み（FB・Threadsは動画がそろい自動で出る）／前＝OK済み・予約前／予＝予定に入っている（OK済み・予約したかは担当の記録）／"
          "動＝文はあるが動画の写し待ち／作＝動画を作っている／待＝OK待ち／片＝FacebookかThreadsの片方だけ／空欄＝何もない")


def build(t, entries, yt_plan, lists, fb_plan, has_video, pending):
    """entries=予約と投稿済みの予約（dict）。(表の本文, [(日付, 出す先, 時刻)] OK済みで入っていない分, [(日付, 列)] OK済みなのにまだ予約していない分) を返す。"""
    days = [t.date() + dt.timedelta(days=i) for i in range(1, DAYS + 1)]
    cell, half, fb_ids = {}, {}, {str(e.get(k)) for e in fb_plan or [] for k in ("yt", "old_yt") if e.get(k)}
    can = {"FB・Threads": fb_plan is not None, "TikTok": (lists or {}).get("tiktok") is not None}  # 一覧が読めない所は「入っていない」と言わない

    def put(col, at, mark):
        cell[(col, str(at)[:10])] = mark

    for p in pending or []:
        put(p.get("col"), p.get("date"), "前")
    for sns, key, mark in (("youtube", "yt", None), ("tiktok", "tt", "予"), ("bilibili", "bili", None)):
        for x in (lists or {}).get(sns) or []:
            at = str(x.get("at", ""))
            col = "bili" if sns == "bilibili" else key + at[11:13]
            if x.get("ok", True) is False:
                put(col, at, "待")
            elif x.get("ready", True) is False:
                put(col, at, "作")
            else:
                put(col, at, mark or ("前" if sns == "youtube" else "予"))
    ids = {}
    for x in yt_plan or []:
        at = str(x.get("at", ""))
        ids[("yt" + at[11:13], at[:10])] = x.get("id")
        put("yt" + at[11:13], at, "済")
    for e in fb_plan or []:
        col = "fb" + str(e.get("time", ""))[:2]
        put(col, e.get("date"), "済" if e.get("fb_video") or has_video(e) else "動")
    for it in entries:
        at, sns = str(it.get("at", "")), it.get("platform")
        hh = at[11:13]
        if sns == "instagram" and it.get("kind") != "story":
            put("ig22" if hh >= "20" else "ig12" if hh >= "11" else "ig09", at, "済")
        elif sns == "x":
            put("x", at, "済")
        elif sns in ("facebook", "threads") and hh in ("09", "12", "19"):
            half.setdefault(("fb" + hh, at[:10]), set()).add(sns)
    for (col, day), both in half.items():
        if len(both) == 2:
            put(col, day, "済")
        elif not cell.get((col, day)):
            put(col, day, "片")  # FacebookかThreadsの片方だけ
    missing, unbooked = [], [(d, c) for (c, d), m in cell.items() if m == "前" and (c[:2] != "yt" or yt_plan is not None)]
    for d in days:
        for hh in ("12", "19"):
            if cell.get(("yt" + hh, str(d))) in ("済", "前"):
                vid = ids.get(("yt" + hh, str(d)))  # 番号が分かるときは、同じ動画が予定表にあるかまで見る
                if can["FB・Threads"] and (cell.get(("fb" + hh, str(d)), "片") == "片" or vid and vid not in fb_ids):
                    missing.append((str(d), "FB・Threads", hh))
                if can["TikTok"] and not cell.get(("tt" + hh, str(d))):
                    missing.append((str(d), "TikTok", hh))
    lines = ["# 予約の表（日付×出す先）", "", LEGEND, "", "| 日付 | " + " | ".join(n for _, n in COLS) + " |",
             "|" + "---|" * (len(COLS) + 1)]
    for d in days:
        wd = "月火水木金土日"[d.weekday()]
        lines.append(f"| {d.month}/{d.day}({wd}) | " + " | ".join(cell.get((c, str(d)), "") for c, _ in COLS) + " |")
    lines += ["", "## OK済みなのに入っていない（YouTubeの枠と比べた分）", ""]
    for who in ("FB・Threads", "TikTok"):
        m = [f"{int(d[5:7])}/{int(d[8:])} {int(h)}時" for d, w, h in missing if w == who]
        lines.append(f"- {who}：" + ("確かめられません（一覧が読めない）" if not can[who] or not yt_plan else "、".join(m) if m else "なし"))
    lines += ["", "インスタ・Facebookの動画はDropboxの容量のため、出る1週間前から置きます。"]
    return "\n".join(lines) + "\n", missing, sorted(unbooked)
