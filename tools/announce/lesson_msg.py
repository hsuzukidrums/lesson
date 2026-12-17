#!/usr/bin/env python3
"""生徒さんへのスタジオ連絡の下書きを作る（送らない）。

鈴木さんが「スタジオを予約した」と知らせてから使う（2026-12-17 鈴木さん）。
Claudeは予約の連絡とLessonカレンダーから日時・スタジオ・部屋名・代金を拾って渡すだけで、
文の形は lessons/LINE定型文_スタジオ予約連絡.md の決まりどおりにこのプログラムが作る。
生徒さんの名前は受け取らない（公開のリポジトリに残さないため）。何も送らない。

  python3 tools/announce/lesson_msg.py 2026-12-18 13:00 --studio 西調布
  python3 tools/announce/lesson_msg.py 2026-12-19 10:30 --hours 2 --studio ペンタ --room A3 --fee 3300
  python3 tools/announce/lesson_msg.py 2026-12-18 13:00 --studio 調布 --first   # 初回の人はGmailで送る
  python3 tools/announce/lesson_msg.py --test
"""
import datetime as dt
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
JST = dt.timezone(dt.timedelta(hours=9))
WD = "月火水木金土日"


def studios():
    return json.loads((ROOT / "announce/studios.json").read_text())["studios"]




def find_studio(ev, table):
    text = ev["where"] + " " + ev["title"]
    for s in table:
        if any(m.lower() in text.lower() for m in s["match"]):
            return s
    return None


def draft(ev, table):
    s, e = ev["start"], ev["end"]
    hours = round((e - s).total_seconds() / 3600, 2)
    st = find_studio(ev, table)
    first = "初回" in ev["title"]
    ask = []
    lines = [f"{s.month:02d}月{s.day:02d}日({WD[s.weekday()]})"]
    t = f"{s:%H:%M}〜" + (f"{e:%H:%M}" if hours >= 2 else "")
    if not st:
        ask.append("スタジオが予定から分からない")
        place = "(スタジオ名)(部屋名)"
    else:
        place = st["name"] + ("(部屋名)" if st["room"] else "")
        if st["room"]:
            ask.append("部屋名")
    lines.append(f"{t} {place}でレッスンよろしくお願いします！")
    if st and st["fee_per_hour"]:
        lines.append(f"スタジオ代は{int(st['fee_per_hour'] * hours):,}円になります。")
    else:
        lines.append("スタジオ代は0000円になります。")
        ask.append("スタジオ代")
    if st and st["url"]:
        lines.append(st["url"])
    return {"uid": ev["uid"], "when": s.isoformat(), "student": ev["title"],
            "send_by": "Gmail（初回の人）" if first else "LINE",
            "text": "\n".join(lines), "ask": ask,
            "ready": not ask}



def one(day, time, hours=1.0, studio="", room=None, fee=None, first=False):
    s = dt.datetime.strptime(f"{day} {time}", "%Y-%m-%d %H:%M").replace(tzinfo=JST)
    ev = {"start": s, "end": s + dt.timedelta(hours=hours), "title": "初回" if first else "",
          "where": studio, "uid": ""}
    d = draft(ev, studios())
    if room:
        d["text"] = d["text"].replace("(部屋名)", room)
        d["ask"] = [a for a in d["ask"] if a != "部屋名"]
    if fee is not None:
        d["text"] = d["text"].replace("0000円", f"{fee:,}円")
        d["ask"] = [a for a in d["ask"] if a != "スタジオ代"]
    d["ready"] = not d["ask"]
    return d


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("day", nargs="?")
    ap.add_argument("time", nargs="?")
    ap.add_argument("--hours", type=float, default=1.0)
    ap.add_argument("--studio", default="")
    ap.add_argument("--room")
    ap.add_argument("--fee", type=int)
    ap.add_argument("--first", action="store_true")
    ap.add_argument("--test", action="store_true")
    a = ap.parse_args()
    if a.test:
        cases = [("2026-12-18", "13:00", 1, "西調布", None, None, True),
                 ("2026-12-20", "15:00", 2, "Studio Reimei", None, None, False),
                 ("2026-12-19", "10:30", 1, "スタジオペンタ新宿", "A3", 3300, False),
                 ("2026-12-19", "11:30", 1, "ペンタ", None, None, False),
                 ("2026-12-19", "11:30", 1, "どこか", None, None, False)]
        for c in cases:
            d = one(*c)
            print(f"--- 送り方: {d['send_by']} / 聞くこと: {d['ask'] or 'なし'}\n{d['text']}")
        return
    if not (a.day and a.time):
        ap.error("日付と時刻を入れてください（例：2026-12-18 13:00）")
    d = one(a.day, a.time, a.hours, a.studio, a.room, a.fee, a.first)
    print(f"送り方: {d['send_by']} / 鈴木さんに聞くこと: {'、'.join(d['ask']) or 'なし'}")
    print(d["text"])


if __name__ == "__main__":
    main()
