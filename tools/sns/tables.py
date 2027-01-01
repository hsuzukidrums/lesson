#!/usr/bin/env python3
"""SNSの分析に使う表を、毎朝の数字から自動で作る（AIは使わない・読み取りだけ・投稿しない）。
daily_check.py のあとに動く。読み解きと次の手はClaudeが続ける。
このリポジトリは公開なので、数字は Dropbox の非公開の場所だけに置く:
  /sns-analysis/tables.md            いちばん新しい表
  /sns-analysis/weekly/YYYY-MM-DD.md 木曜だけ、その日の表を残す
  /sns-analysis/snaps.json           毎日の数字の控え（3日後の数字と国別の差に使う。直近40日分だけ持つ）
  /sns-analysis/goals_seed.json      このしくみより前の人数（あれば読む）
自動で取れないもの（表の末尾にも書く）: 投稿ごとのフォロー数、TikTok、ビリビリ、YouTubeの吹き替え・字幕の言語別。
使い方: tables.py / tables.py --dry（保存せずに表示）
"""
import csv, datetime as dt, json, os, statistics, sys, urllib.parse
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import daily_check as d  # noqa: E402

ROOT = os.path.join(HERE, "..", "..")
JST, OUT = d.JST, d.OUT
KEEP_DAYS = 36       # 控えに入れる投稿の日数
W = "月火水木金土日"
GOALS = (("ig_followers", "インスタ（5月末）", 11000, dt.date(2027, 5, 31)), ("ig_followers", "インスタ（年末）", 20000, dt.date(2027, 12, 31)),
         ("yt_subs", "YouTube", 100000, None), ("x_followers", "X", 10000, None))
JP = {"JP": "日本", "US": "アメリカ", "BR": "ブラジル", "GB": "イギリス", "MX": "メキシコ", "IT": "イタリア", "DE": "ドイツ", "FR": "フランス",
      "ES": "スペイン", "KR": "韓国", "TW": "台湾", "ID": "インドネシア", "IN": "インド", "CA": "カナダ", "AU": "オーストラリア", "TH": "タイ"}


def when(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00").replace("+0000", "+00:00")).astimezone(JST)


def med(xs):
    """真ん中の値。0本のときは None（0回と区別する）。"""
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def n(x, form=",.0f"):
    return "—" if x is None else format(x, form)


def diff(a, b):
    return "—" if a is None or b is None else f"{a - b:+,.0f}"


def rate(a, b, per=1000):
    return None if a is None or not b else a / b * per


# ---------- 数字を取る ----------
def parts(rows, key):
    """内訳つきの値を {内訳: 値} に直す。Metaが返さなかった日は None。"""
    if isinstance(rows, dict) or not rows:
        return None
    b = (rows[0] or {}).get("breakdowns") or []
    if not b or "results" not in b[0]:
        return None
    o = {}
    for r in b[0]["results"]:
        k = r["dimension_values"][key]
        o[k] = o.get(k, 0) + r["value"]
    return o


def slim(now, today):
    """Metaの返事から、表に使う分だけを残す（手元の古い控えもこれで同じ形にできる）。"""
    days = {}
    for k, v in now["days"].items():
        views, fol = parts(v.get("views"), 0), parts(v.get("follows"), 0)
        one = lambda m: v[m][0].get("value") if isinstance(v.get(m), list) and v[m] and v[m][0] else None
        days[k] = {"views": one("views"), "views_nf": None if views is None else views.get("NON_FOLLOWER", 0), "reach": one("reach"),
                   "profile_views": one("profile_views"), "follows": None if fol is None else fol.get("FOLLOWER", 0),
                   "unfollows": None if fol is None else fol.get("NON_FOLLOWER", 0)}
    c = now.get("country", {}).get("follower_demographics")
    country = parts([x.get("total_value") for x in c], 0) if isinstance(c, list) and c else None
    posts = []
    for p in now["posts"]:
        if p.get("media_product_type") == "REELS" and (today - when(p["timestamp"]).date()).days <= KEEP_DAYS:
            p = {**p, "reels_skip_rate": p.get("reels_skip_rate") or None}  # 出してすぐは0で返る（まだ数字がない）
            posts.append({k: p.get(k) for k in ("id", "timestamp", "title", "permalink", "views", "reach", "saved", "shares", "likes",
                                                "comments_count", "ig_reels_avg_watch_time", "reels_skip_rate")})
    return {"at": now["at"], "followers": now.get("followers"), "days": days, "country": country, "posts": posts}


def keep(snaps, today):
    """控えに残す分。投稿は、3日後の数字に使う新しいものだけにして、ファイルを小さく保つ。"""
    o = {}
    for k in sorted(snaps):
        if (today - k).days <= 40:
            at = when(snaps[k]["at"])
            o[k.isoformat()] = {**snaps[k], "early": snaps[k].get("early", []), "posts": [p for p in snaps[k]["posts"] if (at - when(p["timestamp"])).days < 4]}
    return o


def fetch_ig(have=()):
    d.p_meta.page_token()
    ig = d.p_meta.IG_USER_ID
    now = {"at": d.NOW.isoformat(), "followers": d.ig_get(ig, fields="followers_count").get("followers_count"), "days": {}}

    def total(metric, a, b, breakdown=None):
        q = dict(metric=metric, period="day", metric_type="total_value", since=a, until=b)
        if breakdown:
            q["breakdown"] = breakdown
        try:
            return [x.get("total_value") for x in d.ig_get(f"{ig}/insights", **q).get("data", [])]
        except Exception:
            return None

    day0 = d.NOW.replace(hour=0, minute=0, second=0, microsecond=0)
    for i in range(1, 15):  # 今日の分は途中なので取らない。前の4日は遅れて増えるので毎日取り直し、その前は控えにない日だけ
        s = day0 - dt.timedelta(days=i)
        if i > 4 and f"{s:%Y-%m-%d}" in have:
            continue
        a, b = int(s.timestamp()), int((s + dt.timedelta(days=1)).timestamp())
        now["days"][f"{s:%Y-%m-%d}"] = {"follows": total("follows_and_unfollows", a, b, "follow_type"), "views": total("views", a, b, "follow_type,media_product_type"),
                                        "reach": total("reach", a, b, "follow_type,media_product_type"), "profile_views": total("profile_views", a, b)}
    try:
        c = d.ig_get(f"{ig}/insights", metric="follower_demographics", period="lifetime", metric_type="total_value", breakdown="country", timeframe="this_month")
        now["country"] = {"follower_demographics": c.get("data", [])}
    except Exception:
        now["country"] = {}
    posts, after = [], None
    for _ in range(4):
        q = dict(fields="id,caption,timestamp,media_product_type,permalink,comments_count", limit=50)
        if after:
            q["after"] = after
        r = d.ig_get(f"{ig}/media", **q)
        posts += r.get("data", [])
        after = (r.get("paging", {}).get("cursors") or {}).get("after")
        if not after or not r.get("data") or (d.TODAY - when(r["data"][-1]["timestamp"]).date()).days > KEEP_DAYS:
            break
    posts = [p for p in posts if p.get("media_product_type") == "REELS" and (d.TODAY - when(p["timestamp"]).date()).days <= KEEP_DAYS]
    with ThreadPoolExecutor(4) as ex:
        ins = list(ex.map(lambda p: d.ig_insights(p["id"]), posts))
    now["posts"] = [{**p, "title": (p.get("caption") or "").split("\n")[0][:70], **i} for p, i in zip(posts, ins)]
    return slim(now, d.TODAY)


def fetch_fb():
    r = d.ig_get(f"{d.p_meta.FB_PAGE_ID}/videos", type="uploaded", fields="id,created_time,views", limit=60)
    return [{"id": v["id"], "t": v["created_time"], "views": v.get("views")} for v in r.get("data", [])]


def yt_query(end):
    """公式の集計（約3日遅れ）から、終わりの日までの7日とその前の7日を取る。"""
    tok = d.http_json("https://oauth2.googleapis.com/token", data=urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"}).encode())["access_token"]
    H = {"Authorization": "Bearer " + tok}

    def q(a, b, **k):
        p = dict(ids="channel==MINE", startDate=a.isoformat(), endDate=b.isoformat(), **k)
        return d.http_json("https://youtubeanalytics.googleapis.com/v2/reports?" + urllib.parse.urlencode(p), H).get("rows", [])

    def titles(ids):
        r = d.http_json("https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode(dict(part="snippet", id=",".join(ids))), H)
        return {v["id"]: [v["snippet"]["title"], v["snippet"]["publishedAt"]] for v in r["items"]}

    return fetch_yt(end, q, titles)


def fetch_yt(end, q, titles):
    o = {"end": end.isoformat(), "weeks": []}
    for last in (end, end - dt.timedelta(7)):
        a = last - dt.timedelta(6)
        o["weeks"].append({"from": a.isoformat(), "to": last.isoformat(),
                           "total": (q(a, last, metrics="views,subscribersGained,subscribersLost") or [[0, 0, 0]])[0],
                           "type": {r[0]: r[1:] for r in q(a, last, metrics="views,subscribersGained", dimensions="creatorContentType")},
                           "src": {r[0]: r[1] for r in q(a, last, metrics="views", dimensions="insightTrafficSourceType", sort="-views")}})
    m, m0 = (end - dt.timedelta(27), end), (end - dt.timedelta(55), end - dt.timedelta(28))
    o["month"], o["month0"] = ((q(*x, metrics="views,subscribersGained,subscribersLost") or [[0, 0, 0]])[0] for x in (m, m0))
    o["net28"] = o["month"][1] - o["month"][2]
    o["src28"] = {r[0]: r[1] for r in q(*m, metrics="views", dimensions="insightTrafficSourceType", sort="-views")}
    a = end - dt.timedelta(6)
    o["top"] = q(a, end, metrics="views,subscribersGained,averageViewPercentage", dimensions="video", sort="-views", maxResults=12)
    o["gain"] = q(a, end, metrics="subscribersGained,views", dimensions="video", sort="-subscribersGained", maxResults=10)
    o["gain28"] = q(*m, metrics="subscribersGained,views", dimensions="video", sort="-subscribersGained", maxResults=10)
    ids = list(dict.fromkeys(r[0] for r in o["top"] + o["gain"] + o["gain28"]))
    try:
        o["titles"] = titles(ids) if ids else {}
    except Exception:  # 題名が引けなくても、数字は出す
        o["titles"] = {}
    return o


def x_log(path=None):
    """本人Xの記録から、投稿ごとにいちばん新しい数字を1つずつ（返信・リンクだけ・リポストは数えない）。"""
    last = {}
    for line in open(path or os.path.join(HERE, "..", "x", "metrics_log.jsonl"), encoding="utf-8"):
        try:
            r = json.loads(line)
            if r["checked"] >= last.get(r["id"], {"checked": 0})["checked"]:
                last[r["id"]] = r
        except (ValueError, KeyError):
            pass
    o = []
    for r in last.values():
        t = r.get("text_head", "")
        if not t.startswith(("@", "https://t.co", "RT @")):
            o.append({"t": r["created_at"], "kind": d.x_group(t), "title": t.replace("\n", " "), "views": (r.get("public") or {}).get("impression_count")})
    return o


def x_followers():
    path = os.path.join(HERE, "..", "x", "followers.csv")
    if not os.path.exists(path):
        return {}
    return {r["date"]: int(r["followers"]) for r in csv.DictReader(open(path, encoding="utf-8"))}


# ---------- 表を作る（ここから下は通信しない） ----------
def kind_of(p, kinds):
    """予約・アップ係の記録にある種類を使う。記録にない投稿は、文の頭と時刻から決めて（推定）と付ける。"""
    k = kinds.get(p["id"])
    t = when(p["timestamp"])
    if k:
        return "トライアル" if k == "trial" else "短い演奏" if t.date() >= dt.date(2026, 12, 28) and t.hour >= 11 else "メイン"
    return "メイン（推定）" if (p.get("title") or "").startswith("[Live Archive]") else "トライアル（推定）"


def near(rows, day, days, key):
    """days日前にいちばん近い記録（半分〜2倍の範囲）。(値, 実際の日数)"""
    c = [(abs((day - k).days - days), (day - k).days, r[key]) for k, r in rows.items() if r.get(key) and days / 2 <= (day - k).days <= days * 2]
    return (min(c)[2], min(c)[1]) if c else None


def goal_table(hist, yt, today):
    rows = {dt.date.fromisoformat(k): v for k, v in hist.items()}
    L = ["## 目標と人数", "| 目標 | 今 | 残り | 1週間の増え方 | 約1か月の増え方 | 要る数 | 1か月の速さが続くと |", "|---|---|---|---|---|---|---|"]
    for key, name, goal, by in GOALS:
        have = [k for k in sorted(rows) if rows[k].get(key) and k <= today]
        if not have:
            L.append(f"| {name} {goal:,} | 記録なし | | | | | |"); continue
        day = have[-1]
        now = rows[day][key]
        if key == "yt_subs":  # 人数は100人単位に丸められるので、公式の集計の純増を使う
            w = (yt["weeks"][0]["total"][1] - yt["weeks"][0]["total"][2], 7) if yt else None
            m = (yt["net28"], 28) if yt else None
        else:
            w, m = ((now - p[0], p[1]) if p else None for p in (near(rows, day, 7, key), near(rows, day, 28, key)))
        s = lambda p: f"{p[0]:+,}（{p[1]}日、1日{p[0] / p[1]:.1f}人）" if p else "記録不足"
        left = goal - now
        need = f"1日{left / max((by - day).days, 1):.0f}人" if by else f"1年なら1日{left / 365:.0f}人"
        if left <= 0:
            end = "届いた"
        elif not m:
            end = "—"
        elif m[0] <= 0:
            end = "今の増え方では届かない"
        else:
            days = left / (m[0] / m[1])
            e = day + dt.timedelta(days) if days < 3650 else None
            end = f"{e.year}年{e.month}月ごろ" if e else f"約{days / 365:.0f}年後"
        L.append(f"| {name} {goal:,} | {now:,}（{day.month}/{day.day}） | {max(left, 0):,} | {s(w)} | {s(m)} | {need} | {end} |")
    for key, name in (("fb_followers", "Facebook"), ("th_followers", "Threads")):
        have = [k for k in sorted(rows) if rows[k].get(key) and k <= today]
        if have:
            p = near(rows, have[-1], 7, key)
            L.append(f"| {name}（目標なし） | {rows[have[-1]][key]:,}（{have[-1].month}/{have[-1].day}） | | {f'{rows[have[-1]][key] - p[0]:+,}（{p[1]}日）' if p else '記録不足'} | | | |")
    return L + ["見込みは、今の速さが続いた場合の単純な計算。予想ではない。"]


def country_table(snaps, today):
    have = [k for k in sorted(snaps) if snaps[k].get("country") and k <= today]
    L = ["## インスタの国別フォロワー"]
    if not have:
        return L + ["取れなかった"]
    a = have[-1]
    old = [k for k in have if 4 <= (a - k).days <= 10]
    b = min(old, key=lambda k: abs((a - k).days - 7)) if old else None
    A, B = snaps[a]["country"], snaps[b]["country"] if b else {}
    L += [f"| 国 | {a.month}/{a.day} | " + (f"{b.month}/{b.day}から" if b else "前の控えなし") + " |", "|---|---|---|"]
    top = sorted(A, key=lambda k: -A[k])[:12]
    L += [f"| {JP.get(k, k)} | {A[k]:,} | {diff(A[k], B.get(k))} |" for k in top]
    if b and snaps[a].get("followers") and snaps[b].get("followers"):
        al, jp = snaps[a]["followers"] - snaps[b]["followers"], A.get("JP", 0) - B.get("JP", 0)
        L.append(f"全体 {al:+,}、日本 {jp:+,}、日本の外 {al - jp:+,}" + (f"（{(al - jp) / al:.0%}）" if al > 0 else "") + "。国別は上位の国だけが返るので、小さい国の増減は読まない。")
    return L


def merged_days(snaps):
    """同じ日は、あとで取り直した値を使う（空の値では上書きしない）。"""
    o = {}
    for k in sorted(snaps):
        for day, v in snaps[k]["days"].items():
            o.setdefault(day, {}).update({m: x for m, x in v.items() if x is not None})
    return o


def day_table(snaps, today):
    D = merged_days(snaps)
    L = ["## インスタの毎日（直近14日）", "| 日 | 再生 | フォロワー以外の再生 | 割合 | 届いた人 | プロフィールを見た | フォロー | 外した |", "|---|---|---|---|---|---|---|---|"]
    for i in range(14, 0, -1):
        k = today - dt.timedelta(i)
        v = D.get(k.isoformat())
        if v:
            s = rate(v.get("views_nf"), v.get("views"), 100)
            L.append(f"| {k.month}/{k.day}({W[k.weekday()]}) | {n(v.get('views'))} | {n(v.get('views_nf'))} | {n(s, '.0f')}{'%' if s is not None else ''} | {n(v.get('reach'))} | "
                     f"{n(v.get('profile_views'))} | {n(v.get('follows'))} | {n(v.get('unfollows'))} |")
    L.append("いちばん新しい日は、あとで増えることがある。")
    return L


def week_table(snap, kinds, end):
    """公開日で2週に分けた、種類ごとの表。end は新しい週の最後の日。"""
    L = [f"## インスタの週の比べ（公開日で分ける。数字は{when(snap['at']):%m/%d %H:%M}のもの）",
         "| 種類 | 週 | 本数 | 再生の真ん中 | 1,000回以上 | 保存の合計 | 1,000回あたり保存 | 3秒離脱の真ん中 |", "|---|---|---|---|---|---|---|---|"]
    groups, guess = {}, 0
    for p in snap["posts"]:
        back = (end - when(p["timestamp"]).date()).days
        if 0 <= back < 14:
            k = kind_of(p, kinds)
            guess += k.endswith("（推定）")
            groups.setdefault(k.replace("（推定）", ""), {}).setdefault(back // 7, []).append(p)
    for k in sorted(groups):
        for w in (1, 0):
            a = end - dt.timedelta(7 * w + 6)
            ps = [p for p in groups[k].get(w, []) if p.get("views") is not None]
            v, s = sum(p["views"] for p in ps), sum(p.get("saved") or 0 for p in ps)
            sk = med([p.get("reels_skip_rate") for p in ps])
            L.append(f"| {k} | {a.month}/{a.day}〜 | {len(ps)} | {n(med([p['views'] for p in ps]))} | {sum(p['views'] >= 1000 for p in ps)} | {s} | {n(rate(s, v), '.1f')} | {n(sk, '.0f')}{'%' if sk is not None else ''} |")
    if guess:
        L.append(f"予約の記録にない{guess}本は、文の頭から種類を決めた（下の表では「推定」）。")
    L.append("新しい週の分は日が浅いので、差は控えめに見る。同じ日数での比べは下の「3日後の数字」で。")
    return L


def day3(snaps):
    """投稿ごとに、公開から3日以上4日未満で最初に取った数字。なければ入れない。"""
    o = {}
    for k in sorted(snaps):
        for p in snaps[k].get("early", []) + snaps[k]["posts"]:
            at = when(p.get("at") or snaps[k]["at"])
            age = (at - when(p["timestamp"])).total_seconds() / 86400
            if 3 <= age < 4 and p["id"] not in o and p.get("views") is not None:
                o[p["id"]] = {**p, "age": age}
    return o


def reel_table(snaps, kinds, today):
    new, D3 = snaps[max(snaps)], day3(snaps)
    L = ["## リールごとの数字（直近5週。3日後＝公開から3日たって最初の朝の数字）",
         "| 公開 | 種類 | 題 | 3日後の再生 | 3日後の保存 | 1,000回あたり保存 | 3日後の離脱 | 今の再生 | 今の保存 | 今のシェア |", "|---|---|---|---|---|---|---|---|---|---|"]
    for p in sorted(new["posts"], key=lambda p: p["timestamp"]):
        t, q = when(p["timestamp"]), D3.get(p["id"])
        if (today - t.date()).days > 35:
            continue
        sk = q.get("reels_skip_rate") if q else None
        L.append(f"| {t.month}/{t.day}({W[t.weekday()]}) {t:%H:%M} | {kind_of(p, kinds)} | {(p.get('title') or '').replace('|', '/')[:44]} | {n(q['views'] if q else None)} | {n(q.get('saved') if q else None)} | "
                 f"{n(rate(q.get('saved'), q['views']) if q else None, '.1f')} | {n(sk, '.0f')}{'%' if sk is not None else ''} | {n(p.get('views'))} | {n(p.get('saved'))} | {n(p.get('shares'))} |")
    return L


YT_TYPE = {"shorts": "ショート", "videoOnDemand": "ロング", "liveStream": "配信", "posts": "文章の投稿"}
YT_SRC = {"SHORTS": "ショートの流れ", "SUBSCRIBER": "ホームなど登録者向け", "YT_SEARCH": "検索", "RELATED_VIDEO": "関連動画", "YT_CHANNEL": "チャンネルのページ",
          "SHORTS_CONTENT_LINKS": "ショートのリンク", "NOTIFICATION": "通知", "EXT_URL": "外のサイト", "PLAYLIST": "再生リスト", "YT_OTHER_PAGE": "そのほかのYouTubeのページ",
          "NO_LINK_OTHER": "直接・不明", "NO_LINK_EMBEDDED": "埋め込み", "END_SCREEN": "終了画面", "SOUND_PAGE": "音のページ", "HASHTAGS": "ハッシュタグ"}


def yt_table(yt):
    if not yt:
        return ["## YouTube", "取れなかった"]
    a, b = yt["weeks"]
    f = lambda s: f"{int(s[5:7])}/{int(s[8:])}"
    pc = lambda x, y: f"{(x - y) / y:+.0%}" if y else "—"
    L = [f"## YouTube（公式の集計、{f(a['from'])}〜{f(a['to'])}）", f"| | {f(b['from'])}〜{f(b['to'])} | {f(a['from'])}〜{f(a['to'])} | 差 |", "|---|---|---|---|",
         f"| 再生 | {b['total'][0]:,} | {a['total'][0]:,} | {pc(a['total'][0], b['total'][0])} |"]
    x, y = a["total"][1] - a["total"][2], b["total"][1] - b["total"][2]
    L.append(f"| 登録の純増（増えた−減った） | {y:+} | {x:+} | {x - y:+}人 |")
    for k, name in YT_TYPE.items():
        p, q = a["type"].get(k, [0, 0]), b["type"].get(k, [0, 0])
        if p[0] or q[0]:
            L.append(f"| {name}の再生／登録 | {q[0]:,}／{q[1]} | {p[0]:,}／{p[1]} | 再生{pc(p[0], q[0])}、登録{p[1] - q[1]:+}人 |")
    p, q = yt["month"], yt["month0"]
    L += ["", f"28日（{f(a['to'])}まで）：再生 {p[0]:,}（前の28日から{pc(p[0], q[0])}）、登録の純増 {p[1] - p[2]:+}（増えた{p[1]}、減った{p[2]}。前の28日 {q[1] - q[2]:+}）",
          "", "### どこから見られたか", "| 入口 | 前の週 | 直近の週 | 差 | 直近の週の割合 | 28日の割合 |", "|---|---|---|---|---|---|"]
    t7, t28 = sum(a["src"].values()), sum(yt["src28"].values())
    for k in sorted({**a["src"], **b["src"]}, key=lambda k: -a["src"].get(k, 0)):
        p, q = a["src"].get(k, 0), b["src"].get(k, 0)
        if p or q:
            L.append(f"| {YT_SRC.get(k, k)} | {q:,} | {p:,} | {pc(p, q)} | {n(rate(p, t7, 100), '.1f')}% | {n(rate(yt['src28'].get(k, 0), t28, 100), '.1f')}% |")

    def row(i, views, gain, pct):
        t = yt["titles"].get(i, ["（題名なし）", ""])
        when_ = f"{when(t[1]):%y/%m/%d}" if t[1] else "—"
        return f"| {when_} | {t[0].replace('|', '/')[:44]} | {views:,} | +{gain} | {pct} | {i} |"

    L += ["", "### 見られた動画", "| 公開 | 題 | 再生 | 登録 | 見た割合 | 番号 |", "|---|---|---|---|---|---|"]
    L += [row(i, v, g, f"{c:.0f}%") for i, v, g, c in yt["top"]]
    for head, key in (("この週", "gain"), ("28日", "gain28")):
        L += ["", f"### 登録が増えた動画（{head}）", "| 公開 | 題 | 再生 | 登録 | | 番号 |", "|---|---|---|---|---|---|"]
        L += [row(i, v, g, "") for i, g, v in yt[key] if g]
    return L


def two_weeks(title, posts, end, unit):
    """種類ごとに、2週の本数と再生の真ん中を並べる（X・Facebook）。"""
    L = [title, f"| 種類 | 前の週（本数） | 直近の週（本数） | 差 |", "|---|---|---|---|"]
    g = {}
    for p in posts:
        back = (end - when(p["t"]).date()).days
        if 0 <= back < 14 and p.get("views") is not None:
            g.setdefault(p.get("kind", "動画"), ([], []))[back // 7].append(p["views"])
    for k in sorted(g):
        a, b = med(g[k][0]), med(g[k][1])
        L.append(f"| {k} | {n(b)}（{len(g[k][1])}） | {n(a)}（{len(g[k][0])}） | {diff(a, b)}{unit if a is not None and b is not None else ""} |")
    return L if g else L[:1] + ["投稿の数字が取れなかった"]


def build(today, snaps, hist, kinds, yt, xs, fb, notes=()):
    end = today - dt.timedelta(3)  # YouTubeの公式の集計とそろえる
    L = [f"# SNSの表 {today}（自動。手で直さない）", "", f"週の区切り：{end - dt.timedelta(6)}〜{end}（YouTubeの集計が約3日遅れるので、全部そろえる）"]
    L += [f"⚠ {x}" for x in notes]
    parts_ = [goal_table(hist, yt, today)]
    if today not in snaps:
        parts_.append(["## インスタ", "今日の数字が取れなかったので、表を作らない"])
    else:
        parts_ += [country_table(snaps, today), day_table(snaps, today), week_table(snaps[max(snaps)], kinds, end), reel_table(snaps, kinds, today)]
    parts_ += [yt_table(yt), two_weeks("## 本人X（表示回数の真ん中。返信とリポストは数えない）", xs, end, "回")]
    if fb is not None:
        parts_.append(two_weeks("## Facebookの動画（再生の真ん中）", fb, end, "回"))
    parts_.append(["## 自動で取れないもの", "- インスタの投稿ごとのフォロー数（Metaの管理画面だけ）", "- TikTok、ビリビリ、noteの数字", "- YouTubeの吹き替え・字幕の言語別（Studioだけ）"])
    for p in parts_:
        L += [""] + p
    return "\n".join(L) + "\n"


def main():
    dry, notes = "--dry" in sys.argv, []

    def part(name, f, *a):
        try:
            return f(*a)
        except Exception as e:  # 1つ取れなくても、ほかの表は出す。公開の記録には種類だけ書く
            notes.append(f"{name}は取れなかった（{type(e).__name__}）")
            return None

    try:
        snaps, readable = d.media.read_json(f"{OUT}/snaps.json") or {}, True
    except Exception as e:  # 読めないときは上書きしない（前の控えを消さない）
        snaps, readable = {}, False
        notes.append(f"毎日の控えは読めなかった（{type(e).__name__}）")
    snaps = {dt.date.fromisoformat(k): v for k, v in snaps.items()}
    have = {k for k, v in merged_days(snaps).items() if v.get("views") is not None}
    today_snap = part("インスタ", fetch_ig, have)
    if today_snap and today_snap["posts"]:
        old = snaps.get(d.TODAY)
        if old:  # 同じ日に作り直しても、朝に取った3日後の数字を消さない
            today_snap["early"] = old.get("early", []) + [{**p, "at": old["at"]} for p in old["posts"] if 3 <= (when(old["at"]) - when(p["timestamp"])).total_seconds() / 86400 < 4]
        snaps[d.TODAY] = today_snap
    elif today_snap:
        notes.append("インスタの投稿が1本も返らなかった")
    if today_snap:
        if not today_snap["country"]:
            notes.append("インスタの国別は取れなかった（前の控えの日付で出している）")
        if not any(v["views"] for v in today_snap["days"].values()):
            notes.append("インスタの毎日の数字は取れなかった")
        lost = sum(p["views"] is None for p in today_snap["posts"])
        if lost:
            notes.append(f"インスタの投稿{lost}本の再生は取れなかった")
    seed = part("前の人数の控え", d.media.read_json, f"{OUT}/goals_seed.json") or {}
    hist = part("人数の記録", d.media.read_json, f"{OUT}/history.json") or {}
    hist = {k: {**seed.get(k, {}), **hist.get(k, {})} for k in {**seed, **hist}}
    for k, v in (part("Xの人数", x_followers) or {}).items():
        hist.setdefault(k, {})["x_followers"] = v
    yt = part("YouTubeの集計", yt_query, d.TODAY - dt.timedelta(3))
    xs, fb = part("本人X", x_log) or [], part("Facebook", fetch_fb)
    text = build(d.TODAY, snaps, hist, d.ledger_kinds(), yt, xs, fb, notes)
    if dry:
        print(text); return
    if readable and today_snap and today_snap["posts"]:
        d.media.write_json(f"{OUT}/snaps.json", keep(snaps, d.TODAY))
    d.media.upload(f"{OUT}/tables.md", text.encode())
    if d.TODAY.weekday() == 3:
        d.media.upload(f"{OUT}/weekly/{d.TODAY}.md", text.encode())
    print("表をDropboxに保存しました")
    if notes:
        print("取れなかったもの：" + "、".join(notes)); sys.exit(1)


if __name__ == "__main__":
    main()
