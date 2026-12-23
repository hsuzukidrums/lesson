#!/usr/bin/env python3
"""YouTubeで予約済みの日時を Dropbox の /post-bot/yt_plan.json に置く（動画編集アプリが下書きの日を選ぶのに使う）。
形は shorts/schedule.json と同じ一覧 [{"id", "kind", "at"}]。読むだけで、YouTubeは何も変えない。
checked は確かめた時刻：中身が同じだとDropboxの更新日時が変わらず、アプリが古い一覧と見なすので毎回書き換える。
取れなければ失敗で終わり、前の一覧は残る（72時間たつとアプリは下書きを作らなくなる）。"""
import os, sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "post"))
from daily_stats import JST, get, token  # noqa: E402

STORE = "/post-bot/yt_plan.json"


def scheduled(tok, now):
    ch = get("channels", tok, part="contentDetails", mine="true")["items"][0]
    ids, page = [], None
    while True:  # 予約中は公開日がないので、日付で打ち切らず全部たどる
        q = dict(part="contentDetails", playlistId=ch["contentDetails"]["relatedPlaylists"]["uploads"], maxResults=50)
        if page:
            q["pageToken"] = page
        r = get("playlistItems", tok, **q)
        ids += [it["contentDetails"]["videoId"] for it in r["items"]]
        page = r.get("nextPageToken")
        if not page:
            break
    rows = []
    for i in range(0, len(ids), 50):
        for v in get("videos", tok, part="status", id=",".join(ids[i:i + 50]))["items"]:
            at = v["status"].get("publishAt")
            if not at or v["status"].get("privacyStatus") != "private":
                continue
            when = datetime.fromisoformat(at.replace("Z", "+00:00"))
            if when > now:
                rows.append({"id": v["id"], "kind": "scheduled", "at": when.astimezone(JST).isoformat(),
                             "checked": now.astimezone(JST).isoformat(timespec="seconds")})
    return sorted(rows, key=lambda x: x["at"])


def main():
    rows = scheduled(token(), datetime.now(timezone.utc))
    import media
    media.write_json(STORE, rows)
    print(f"予約の一覧を置きました（{len(rows)}件）")


if __name__ == "__main__":
    main()
