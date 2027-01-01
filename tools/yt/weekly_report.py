#!/usr/bin/env python3
"""週の数字の表を木曜の朝に stats/youtube_week_report.md に作る（AIは使わない・読むだけ）。
公式の分析データ（YouTube Analytics API）と、題名を読む videos.list を使う。Studioの画面にしかない数字は入らない。
期間は記入日の2日前まで（集計の遅れ）。--force で曜日に関係なく作る。
"""
import sys, urllib.parse, urllib.request, json
from datetime import date, datetime, timedelta

from daily_stats import JST, get, token

OUT = "stats/youtube_week_report.md"
REPORTS = "https://youtubeanalytics.googleapis.com/v2/reports?"
SOURCES = {"SHORTS": "ショートフィード", "SUBSCRIBER": "ブラウジングなど登録者向け", "YT_SEARCH": "YouTube検索",
           "RELATED_VIDEO": "関連動画", "YT_CHANNEL": "チャンネルページ", "NOTIFICATION": "通知", "EXT_URL": "外部",
           "PLAYLIST": "再生リスト", "YT_OTHER_PAGE": "その他のYouTubeのページ", "NO_LINK_OTHER": "直接・不明",
           "NO_LINK_EMBEDDED": "埋め込み", "END_SCREEN": "終了画面"}


def analytics(tok, start, end, metrics, **q):
    q.update(ids="channel==MINE", startDate=str(start), endDate=str(end), metrics=metrics)
    req = urllib.request.Request(REPORTS + urllib.parse.urlencode(q), headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r).get("rows") or []
    except urllib.error.HTTPError as e:
        raise SystemExit(f"YouTube Analytics: HTTP {e.code}")


def build(today, ask, titles):
    """ask(start, end, metrics, **q) は行の一覧、titles(ids) は {id: 題名} を返す。"""
    end = today - timedelta(days=2)
    span = {n: (end - timedelta(days=n - 1), end) for n in (7, 28)}

    def md(d):
        return f"{d.month}/{d.day}"

    out = [f"# YouTubeの週の数字（自動。手で直さない）", "",
           f"### {today} 作成（期間 7日={md(span[7][0])}〜{md(end)}、28日={md(span[28][0])}〜{md(end)}）", ""]
    for n, (a, b) in span.items():
        cur = ask(a, b, "subscribersGained,subscribersLost,views")
        if not cur:
            raise SystemExit("分析データがまだありません")
        gain, lost, views = cur[0]
        p = ask(a - timedelta(days=n), a - timedelta(days=1), "subscribersGained,subscribersLost,views")
        prev = f"前の{n}日 {p[0][0] - p[0][1]:+,} / {p[0][2]:,}" if p else "前の期間は記録なし"
        out.append(f"- {n}日：登録者 {gain - lost:+,}（増{gain:,}、減{lost:,}）、再生 {views:,}（{prev}）")
    kinds = {r[0]: r[1:] for r in ask(*span[7], "subscribersGained,views", dimensions="creatorContentType")}
    for key, name in (("videoOnDemand", "ロング"), ("shorts", "ショート")):
        if key in kinds:
            out.append(f"- {name}だけの7日：登録者 {kinds[key][0]:+,}、再生 {kinds[key][1]:,}")
    out.append("")
    for n in (7, 28):
        rows = sorted(ask(*span[n], "views", dimensions="insightTrafficSourceType"), key=lambda r: -r[1])
        total = sum(r[1] for r in rows) or 1
        out.append(f"- 流入元（{n}日、再生の割合）：" + "、".join(
            f"{SOURCES.get(k, k)} {v / total:.1%}" for k, v in rows if v / total >= 0.005))
    for n in (7, 28):
        rows = ask(*span[n], "subscribersGained,views", dimensions="video", sort="-subscribersGained", maxResults=10)
        names = titles([r[0] for r in rows])
        out += ["", f"動画別の登録者増 上位10（{n}日）", "", "| 順位 | 動画 | 登録者増 | 再生 |", "|---|---|---|---|"]
        out += [f"| {i} | {names.get(v, v).split(' #')[0].replace('|', '／')} | +{g:,} | {w:,} |"
                for i, (v, g, w) in enumerate(rows, 1)]
    out += ["", "Studioの画面にしかない数字（視聴を選んだ割合、通常の幅）と読み解きは入りません。直近の1〜2日の分は、あとから増えることがあります。"]
    return "\n".join(out) + "\n"


def main():
    today = datetime.now(JST).date()
    if "--force" not in sys.argv:
        if today.weekday() != 3:
            return
        try:
            if f"### {today} 作成" in open(OUT).read():
                return
        except FileNotFoundError:
            pass
    tok = token()

    def titles(ids):
        if not ids:
            return {}
        return {v["id"]: v["snippet"]["title"] for v in get("videos", tok, part="snippet", id=",".join(ids))["items"]}

    text = build(today, lambda a, b, m, **q: analytics(tok, a, b, m, **q), titles)
    open(OUT, "w").write(text)
    print("週の数字を作りました")


if __name__ == "__main__":
    main()
