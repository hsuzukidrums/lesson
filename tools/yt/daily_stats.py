#!/usr/bin/env python3
"""YouTubeの数字を毎朝記録する（AIは使わない）。
- stats/youtube_daily.csv : 日付, 登録者数, 総再生数, 動画数
- stats/youtube_videos.csv: 日付, 動画ID, 公開日時, 長さ(秒), 再生, いいね, コメント（直近90日に公開した公開動画）
鍵は環境変数 YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN。値は表示しない。
"""
import csv, json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
API = "https://www.googleapis.com/youtube/v3/"


def token():
    data = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"}).encode()
    with urllib.request.urlopen("https://oauth2.googleapis.com/token", data, timeout=60) as r:
        return json.load(r)["access_token"]


def get(path, tok, **q):
    req = urllib.request.Request(API + path + "?" + urllib.parse.urlencode(q), headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:  # 403の理由（quotaExceeded など）を記録に出す
        try:
            why = json.load(e)["error"]["errors"][0]["reason"]
        except Exception:  # noqa: BLE001
            why = "理由不明"
        raise SystemExit(f"YouTube {path}: HTTP {e.code} {why}")


def secs(d):
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return ""
    dd, h, mi, s = (int(x or 0) for x in m.groups())
    return dd * 86400 + h * 3600 + mi * 60 + s


def append(path, header, rows):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(header)
        w.writerows(rows)


def main():
    today = datetime.now(JST).strftime("%Y-%m-%d")
    daily = "stats/youtube_daily.csv"
    if os.path.exists(daily) and any(l.startswith(today + ",") for l in open(daily)):
        print("今日の分は記録済み"); return
    tok = token()
    ch = get("channels", tok, part="statistics,contentDetails", mine="true")["items"][0]
    st = ch["statistics"]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    since = datetime.now(timezone.utc) - timedelta(days=90)
    ids, page = [], None
    while True:
        q = dict(part="contentDetails", playlistId=uploads, maxResults=50)
        if page:
            q["pageToken"] = page
        r = get("playlistItems", tok, **q)
        stop = False
        for it in r["items"]:
            pub = it["contentDetails"].get("videoPublishedAt")
            if pub and datetime.fromisoformat(pub.replace("Z", "+00:00")) < since:
                stop = True; break
            ids.append(it["contentDetails"]["videoId"])
        page = r.get("nextPageToken")
        if stop or not page:
            break
    rows = []
    for i in range(0, len(ids), 50):
        r = get("videos", tok, part="statistics,contentDetails,snippet,status", id=",".join(ids[i:i + 50]))
        for v in r["items"]:
            if v["status"].get("privacyStatus") != "public":
                continue
            s = v["statistics"]
            rows.append([today, v["id"], v["snippet"]["publishedAt"], secs(v["contentDetails"]["duration"]),
                         s.get("viewCount", ""), s.get("likeCount", ""), s.get("commentCount", "")])
    append(daily, ["date", "subscribers", "views", "videos"],
           [[today, st.get("subscriberCount"), st.get("viewCount"), st.get("videoCount")]])
    append("stats/youtube_videos.csv", ["date", "video_id", "published_at", "seconds", "views", "likes", "comments"], rows)
    print(f"記録しました：登録者 {st.get('subscriberCount')}、動画 {len(rows)} 本")


if __name__ == "__main__":
    sys.exit(main())
