#!/usr/bin/env python3
"""YouTubeの週のまとめを stats/youtube_weekly.md に作る（AIは使わない）。
daily_stats.py が記録したCSVだけを読むので、YouTube APIの枠は使わない。
"""
import csv, sys
from datetime import date, datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))


def load(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def build(daily, videos):
    days = {r["date"]: r for r in daily}  # 同じ日の行が重なったら後の行を使う
    out = ["# YouTubeの週のまとめ（自動。手で直さない）", "", "## 毎日", "",
           "| 日付 | 登録者 | 総再生 | 前の日から | 動画数 |", "|---|---|---|---|---|"]
    for d in sorted(days)[-14:]:
        r = days[d]
        prev = days.get(str(date.fromisoformat(d) - timedelta(days=1)))
        diff = f"+{int(r['views']) - int(prev['views']):,}" if prev else "記録なし"
        out.append(f"| {d} | {int(r['subscribers']):,} | {int(r['views']):,} | {diff} | {r['videos']} |")

    vids = {}
    for r in videos:
        v = vids.setdefault(r["video_id"], {"pub": r["published_at"], "sec": int(r["seconds"] or 0), "at": {}})
        t = datetime.fromisoformat(v["pub"].replace("Z", "+00:00")).astimezone(JST)
        v["jst"] = t
        v["at"][(date.fromisoformat(r["date"]) - t.date()).days] = int(r["views"] or 0)
    if not days:
        return "\n".join(out) + "\n"
    last = date.fromisoformat(max(days))
    recent = sorted((v["jst"], i, v) for i, v in vids.items() if (last - v["jst"].date()).days <= 21)

    def at(v, n):
        return f"{v['at'][n]:,}" if n in v["at"] else "—"

    for title, keep in (("ショート（3分以内）", lambda s: s <= 180), ("長い動画", lambda s: s > 180)):
        out += ["", f"## {title}　直近3週に公開", "", "| 公開（日本時間） | 動画 | 3日後 | 7日後 | 14日後 |", "|---|---|---|---|---|"]
        out += [f"| {t:%m/%d %H:%M} | https://youtu.be/{i} | {at(v, 3)} | {at(v, 7)} | {at(v, 14)} |"
                for t, i, v in recent if keep(v["sec"])]

    out += ["", "## 公開時刻ごとのショート（3日後の再生の中央値、直近90日の記録分）", "", "| 時台 | 本数 | 中央値 |", "|---|---|---|"]
    hours = {}
    for v in vids.values():
        if v["sec"] <= 180 and 3 in v["at"]:
            hours.setdefault(v["jst"].hour, []).append(v["at"][3])
    for h in sorted(hours):
        x = sorted(hours[h])
        m = (x[(len(x) - 1) // 2] + x[len(x) // 2]) // 2
        out.append(f"| {h}時 | {len(x)} | {m:,} |")
    out += ["", "登録者の増えた動画・流入元はStudioにしかないので、ここには入りません。"]
    return "\n".join(out) + "\n"


def main():
    text = build(load("stats/youtube_daily.csv"), load("stats/youtube_videos.csv"))
    open("stats/youtube_weekly.md", "w").write(text)
    print("週のまとめを作りました")


if __name__ == "__main__":
    sys.exit(main())
