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
    rows, got = [], set()
    for i in range(0, len(ids), 50):
        for v in get("videos", tok, part="status", id=",".join(ids[i:i + 50]))["items"]:
            got.add(v["id"])
            at = v["status"].get("publishAt")
            if not at or v["status"].get("privacyStatus") != "private":
                continue
            when = datetime.fromisoformat(at.replace("Z", "+00:00"))
            if when > now:
                rows.append({"id": v["id"], "kind": "scheduled", "at": when.astimezone(JST).isoformat(),
                             "checked": now.astimezone(JST).isoformat(timespec="seconds")})
    return sorted(rows, key=lambda x: x["at"]), got


def main():
    now = datetime.now(timezone.utc)
    rows, got = scheduled(token(), now)
    import media
    old = media.read_ledger(STORE)
    if not rows:  # 返事の欠けで0件になると、下書きが全部空いていると見る。前の一覧の予約が残るうちは書かない
        if not isinstance(old, list) or any(datetime.fromisoformat(x["at"]) > now for x in old):
            sys.exit("YouTubeの予約が0件と返ったが、信用できないので書かない（前の一覧に今後の予約があるか、一覧がまだない）")
    if isinstance(old, list):  # 返事から抜けた動画は、前の一覧の予約を残す（空いている日と見ない）
        lost = [x for x in old if x.get("id") not in got and datetime.fromisoformat(x["at"]) > now]
        if lost:
            print(f"⚠ 返事から抜けた予約 {len(lost)}件は前のまま残した")
            stamp = now.astimezone(JST).isoformat(timespec="seconds")
            rows = sorted(rows + [dict(x, checked=stamp) for x in lost], key=lambda x: x["at"])
    media.write_json(STORE, rows)
    print(f"予約の一覧を置きました（{len(rows)}件）")


if __name__ == "__main__":
    main()
