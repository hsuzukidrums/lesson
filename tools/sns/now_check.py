"""いまのインスタの人数と、投稿ごとの再生などを取る（読み取りだけ。毎朝の記録は書き換えない）。
結果は Dropbox の非公開の場所 /sns-analysis/now.json へ。"""
import datetime as dt
import json
from concurrent.futures import ThreadPoolExecutor

import daily_check as d

p_meta, media = d.p_meta, d.media


def total(ig, metric, since, until, breakdown=None):
    q = dict(metric=metric, period="day", metric_type="total_value", since=since, until=until)
    if breakdown:
        q["breakdown"] = breakdown
    try:
        return [x.get("total_value") for x in d.ig_get(f"{ig}/insights", **q).get("data", [])]
    except Exception as e:
        return {"error": str(e)[:200]}


def main():
    p_meta.page_token()
    ig = p_meta.IG_USER_ID
    out = {"at": d.NOW.isoformat(), "followers": d.ig_get(ig, fields="followers_count").get("followers_count"), "days": {}}
    day0 = d.NOW.replace(hour=0, minute=0, second=0, microsecond=0)
    for i in range(0, 5):
        s = day0 - dt.timedelta(days=i)
        a, b = int(s.timestamp()), int(min(d.NOW, s + dt.timedelta(days=1)).timestamp())
        out["days"][f"{s:%Y-%m-%d}"] = {
            "follows": total(ig, "follows_and_unfollows", a, b, "follow_type"),
            "views": total(ig, "views", a, b, "follow_type,media_product_type"),
            "reach": total(ig, "reach", a, b, "follow_type,media_product_type"),
            "profile_views": total(ig, "profile_views", a, b),
        }
    posts, after = [], None
    for _ in range(8):
        q = dict(fields="id,caption,timestamp,media_product_type,permalink,like_count,comments_count", limit=50)
        if after:
            q["after"] = after
        r = d.ig_get(f"{ig}/media", **q)
        posts += r.get("data", [])
        after = (r.get("paging", {}).get("cursors") or {}).get("after")
        if not after or not r.get("data"):
            break

    def one(m):
        x = {k: m.get(k) for k in ("id", "timestamp", "media_product_type", "permalink", "like_count", "comments_count")}
        return {**x, "title": (m.get("caption") or "").split("\n")[0][:70], **d.ig_insights(m["id"])}

    with ThreadPoolExecutor(6) as ex:
        out["posts"] = list(ex.map(one, posts))
    out["errors"] = d.IG_ERR
    media.upload(f"{d.OUT}/now.json", json.dumps(out, ensure_ascii=False).encode())
    print("Dropbox に保存しました", len(posts), "本")


if __name__ == "__main__":
    main()
