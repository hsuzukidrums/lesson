#!/usr/bin/env python3
"""告知係：本人Xのライブ告知の下書きを、決まり（producer/x-本人/告知ルール.md）どおりに毎朝1本作る。
Claude を使わずに動く。投稿はしない。下書きは post-queue/drafts/ に置き、鈴木さんのOKのあと
tools/post/approve.py で予約に移す（OKなしでは出ない）。

  python3 tools/announce/xdraft.py               今日の下書きを作る
  python3 tools/announce/xdraft.py --day 2026-12-13 --print   その日なら何を出すかを表示だけ
データ: announce/gigs.json（ライブの一覧）、announce/history.jsonl（出した告知の記録）
"""
import argparse, datetime as dt, json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "post"))
import rules  # noqa: E402

JST = dt.timezone(dt.timedelta(hours=9))
WD = "月火水木金土日"
HORIZON = 92          # 約3ヶ月先まで
SHIFT = 2             # 目安の日は前後2日までずらしてよい
LEADER_T = [90, 60, 30, 21, 14, 7, 3]   # 前日(1)・当日(0)は別扱い
OTHER_T = [90, 60, 30]
TIME = "08:17"        # 朝8時台（12/21 鈴木さん「朝ライブ告知分」。:00 と :30 は避ける）


def load(root=ROOT):
    g = json.load(open(os.path.join(root, "announce", "gigs.json"), encoding="utf-8"))["gigs"]
    hp = os.path.join(root, "announce", "history.jsonl")
    h = [json.loads(l) for l in open(hp, encoding="utf-8") if l.strip()] if os.path.exists(hp) else []
    for x in g:
        x["_d"] = dt.date.fromisoformat(x["date"])
    return g, h


def md(d):
    return f"{d.month}/{d.day}({WD[d.weekday()]})"


def post_time(g, days):
    """出す時刻。当日は開演の2時間以上前で、朝8時台に収まらなければ None（当日は出さない）。"""
    if days != 0 or not g.get("start"):
        return TIME
    h, m = map(int, g["start"].split(":"))
    lim = h * 60 + m - 120
    if lim >= 8 * 60 + 17:
        return TIME
    if lim >= 8 * 60:
        return f"{lim // 60:02d}:{lim % 60:02d}"
    return None


def tier_of(gig, days, history, today):
    """今日がこのライブの「告知する日」なら (優先順位, 目安の日数) を返す。小さいほど先。"""
    if days == 0 and post_time(gig, 0) is None:
        return None   # 開演が早く、朝8時台では2時間前に間に合わない
    if gig["leader"]:
        if days == 1:
            return 1, 1
        if days == 0:
            return 2, 0
    else:
        if days == 1:
            return 3, 1
        if days == 0 and not any(e["gig"] == gig["id"] and e["day"] == str(today - dt.timedelta(days=1)) for e in history):
            return 3, 0   # 前日に出せなかったときだけ当日
    return None


def announced_between(history, gid, a, b):
    return any(e["gig"] == gid and a <= dt.date.fromisoformat(e["day"]) <= b for e in history)


def milestones(gig, days, today, history, exact_days):
    """3日前〜3ヶ月前の目安。今日がちょうどその日か、ずれ(前後2日)で出すべき日なら返す。"""
    ts = LEADER_T if gig["leader"] else OTHER_T
    out = []
    for t in ts:
        target = gig["_d"] - dt.timedelta(days=t)
        lo, hi = target - dt.timedelta(days=SHIFT), target + dt.timedelta(days=SHIFT)
        # 目安の前日〜2日後に出していれば済み。1週間前より早い目安は、2日前に前倒しで出した分も済みにする
        # （12/25に前倒しで出した2週間前の告知が、翌日もう一度選ばれた）
        done_from = lo if t >= 7 else target - dt.timedelta(days=1)
        if not (lo <= today <= hi) or announced_between(history, gig["id"], done_from, hi):
            continue
        if hi > today and announced_between(history, gig["id"], today - dt.timedelta(days=1), today):
            continue            # 前の日に同じライブを出していれば、2日続けない（まだ出せる日が残っているので翌日に回す）
        if today == target:
            out.append((t, 0))
        elif today > target:
            out.append((t, (today - target).days))          # 目安の日に出せなかった分
        else:
            # 目安の日が他の告知で埋まっているときだけ前倒し
            if any(d in exact_days for d in (target,)):
                out.append((t, (target - today).days))
    return out


def exact_map(gigs, history, day):
    """day に「ちょうど目安の日」や前日・当日が来るライブ（前倒しの判断用）。"""
    s = set()
    for g in gigs:
        dd = (g["_d"] - day).days
        if dd < 0 or not usable(g):
            continue
        ts = (LEADER_T if g["leader"] else OTHER_T) + [1]
        if dd in ts or (g["leader"] and dd == 0):
            s.add(g["id"])
    return s


def usable(g):
    return g.get("announce", True) and g.get("ready")


def choose(gigs, history, today):
    cands = [g for g in gigs if usable(g) and 0 <= (g["_d"] - today).days <= HORIZON]
    yest = str(today - dt.timedelta(days=1))
    if any(e["day"] == str(today) for e in history):
        return None, "今日はもう告知を出した（1日1本）"
    picks = []
    for g in cands:
        days = (g["_d"] - today).days
        t = tier_of(g, days, history, today)
        if t:
            picks.append((t[0], days, g, f"{'リーダーライブ' if g['leader'] else '他の人リーダー'}の{'前日' if t[1] == 1 else '当日'}"))
    if not picks:
        # 目安の日（3日前〜3ヶ月前）
        for g in cands:
            days = (g["_d"] - today).days
            # 明日以降に「ちょうど目安の日」が他のライブで埋まっているか
            exact_days = set()
            for t in (LEADER_T if g["leader"] else OTHER_T):
                target = g["_d"] - dt.timedelta(days=t)
                if today < target <= today + dt.timedelta(days=SHIFT):
                    if exact_map([x for x in gigs if x["id"] != g["id"]], history, target):
                        exact_days.add(target)
            for t, off in milestones(g, days, today, history, exact_days):
                tier = (4 if t <= 14 else 5) if g["leader"] else 6
                label = {90: "3ヶ月前", 60: "2ヶ月前", 30: "1ヶ月前", 21: "3週間前", 14: "2週間前", 7: "1週間前", 3: "3日前"}[t]
                note = "" if off == 0 else "（目安の日から" + ("ずらした" if off else "") + f"{off}日）"
                picks.append((tier + off / 10, days, g, f"{'リーダーライブ' if g['leader'] else '他の人リーダー'}の{label}{note}"))
    if picks:
        picks.sort(key=lambda p: (p[0], p[1]))
        _, _, g, why = picks[0]
        lost = [f"{md(p[2]['_d'])} {p[2]['name']}（{p[3]}）" for p in picks[1:] if p[0] <= 3]
        if lost:
            why += "。同じ日に重なって出せないもの: " + "、".join(lost) + "（1日1本のため）"
        return g, why
    # 日曜は来週のライブの一覧
    if today.weekday() == 6:
        mon = today + dt.timedelta(days=1)
        nxt = [g for g in gigs if usable(g) and mon <= g["_d"] <= mon + dt.timedelta(days=6)]
        if nxt:
            return {"id": "weekly-" + str(today), "weekly": nxt}, "日曜なので来週のライブの一覧"
    # 当てはまる日がない日：前日と違うライブ（リーダー多め・しばらく出していないもの・近いもの）
    tom = str(today + dt.timedelta(days=1))   # 先に予約した告知（1/10 Trioなど）とも2日続けない
    ylist = [e["gig"] for e in history if e["day"] in (yest, tom)]
    yshop = {g.get("shop") for g in gigs if g["id"] in ylist}
    last3 = {e["gig"] for e in history if today - dt.timedelta(days=3) <= dt.date.fromisoformat(e["day"]) < today}
    pool = [g for g in cands if g["id"] not in ylist and g.get("shop") not in yshop] or [g for g in cands if g["id"] not in ylist]
    if not pool:
        return None, "出せるライブがない（情報がそろったライブがない）"

    def last(g):
        ds = [e["day"] for e in history if e["gig"] == g["id"]]
        return max(ds) if ds else "0000"
    # リーダーライブを多めに。日程の近いもの（3週間以内）を先に、その中でしばらく出していないもの
    pool.sort(key=lambda g: (not g["leader"], (g["_d"] - today).days > 21, g["id"] in last3 and not g["leader"], last(g), g["_d"]))
    g = pool[0]
    return g, f"目安の日に当たるものがない日。前日と違うライブで、{'リーダーライブを優先し、' if g['leader'] else ''}しばらく出していないもの（{(g['_d'] - today).days}日前）"


def prefix(g, today, history):
    days = (g["_d"] - today).days
    if days == 1:
        return "明日 "
    if days == 0:
        return "本日 "
    prev = [e for e in history if e["gig"] == g["id"]]
    if prev and max(prev, key=lambda e: e["day"]).get("prefix"):
        return ""            # 前回に頭の言葉を付けたので、今回は付けない（見た目を変える）
    if not prev:
        return ""
    wk = lambda d: d - dt.timedelta(days=d.weekday())
    if wk(g["_d"]) == wk(today):
        return "今週 "
    if wk(g["_d"]) == wk(today) + dt.timedelta(days=7):
        return "来週 "
    if (g["_d"].year * 12 + g["_d"].month) - (today.year * 12 + today.month) == 1 and days >= 14:
        return "来月 "
    return ""


def compose(g, today, history):
    if g.get("weekly"):
        lines = ["来週のライブ"] + [f"{md(x['_d'])} {x['venue']} {x['name']}" for x in g["weekly"]]
        return "\n".join(lines), None, ""
    p = prefix(g, today, history)
    lines = [f"{p}{md(g['_d'])} {g['venue']}", f"【{g['name']}】"]
    if g.get("members"):
        lines.append(g["members"])
    lines.append("")
    if g.get("times"):           # 1日2回公演など、時刻が2行になるもの（start には1回目の開演を入れる）
        lines += g["times"]
    ts = "" if g.get("times") else " / ".join(x for x in ([f"Open {g['open']}"] if g.get("open") else []) + ([f"Start {g['start']}"] if g.get("start") else []))
    if ts:
        lines.append(ts)
    if g.get("price"):
        lines.append(g["price"])
    if g.get("reserve"):
        lines += ["", g["reserve"]]
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines), (g.get("link") or None), p


def calendar_gaps(gigs, today):
    """Gigカレンダーの非公開iCalアドレス（GIG_ICAL_URL）があれば、一覧にないライブを知らせる。"""
    url = os.environ.get("GIG_ICAL_URL")
    if not url:
        return []
    import urllib.request
    try:
        raw = urllib.request.urlopen(url, timeout=30).read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return [f"カレンダーを読めなかった（{type(e).__name__}）"]
    raw = raw.replace("\r\n ", "").replace("\n ", "")
    have = {}
    for g in gigs:
        if not g.get("announce", True):  # カレンダー側も告知しない予定は数えないので、そろえる
            continue
        have[g["date"]] = have.get(g["date"], 0) + 1
    seen_n, out = {}, []
    for ev in raw.split("BEGIN:VEVENT")[1:]:
        f = {}
        for line in ev.splitlines():
            k, _, v = line.partition(":")
            f.setdefault(k.split(";")[0], v)
        ds = (f.get("DTSTART") or "")[:8]
        if len(ds) != 8:
            continue
        d = dt.date(int(ds[:4]), int(ds[4:6]), int(ds[6:8]))
        title = f.get("SUMMARY", "").replace("\\,", ",")
        desc = f.get("DESCRIPTION", "")
        if not (0 <= (d - today).days <= HORIZON):
            continue
        if "告知" in desc and "しない" in desc or "ocarina" in title.lower():
            continue
        seen_n[str(d)] = seen_n.get(str(d), 0) + 1
        if seen_n[str(d)] <= have.get(str(d), 0):  # 同じ日の2本目以降も、一覧の数より多ければ知らせる
            continue
        out.append(f"{md(d)} {title}：カレンダーにあるが一覧（announce/gigs.json）にない")
    return out


def missing(gigs, today):
    out = calendar_gaps(gigs, today)
    for g in gigs:
        if g.get("announce", True) and not g.get("ready") and 0 <= (g["_d"] - today).days <= HORIZON:
            out.append(f"{md(g['_d'])} {g['venue']} {g['name']}：{g.get('check') or '情報が足りない'}")
    for g in gigs:
        if not (g.get("leader") and g.get("announce", True) and g.get("ready") and 0 <= (g["_d"] - today).days <= HORIZON):
            continue
        if not (g.get("info") or {}).get("venue"):
            out.append(f"{md(g['_d'])} {g['venue']}：日本語のライブ情報（info）がないので、ライブ情報の一覧に入らない")
        if g.get("en") is not None and not g["en"].get("times") and (g.get("open") or g.get("start")):
            out.append(f"{md(g['_d'])} {g['venue']}：一覧に時刻があるのに、英語の時刻の欄が空")
    return out


def make(gigs, history, today):
    """その日の下書き1件。告知がない日は {"day", "none", "missing"}。"""
    g, why = choose(gigs, history, today)
    miss = missing(gigs, today)
    if not g:
        return {"day": str(today), "none": why, "missing": miss}
    text, link, p = compose(g, today, history)
    item = {"platform": "x", "kind": "text", "at": f"{today}T{post_time(g, (g['_d'] - today).days) if not g.get('weekly') else TIME}", "text": text, "announce": True,
            "gig": g["id"], "prefix": p, "why": why}
    if link:
        item["reply"] = link
    item["check_errors"] = list(rules.check(dict(item, ok="(点検用)")))
    return dict(item, missing=miss)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--day")
    a.add_argument("--print", action="store_true", help="表示だけ（ファイルを作らない）")
    a.add_argument("--root", default=ROOT)
    o = a.parse_args()
    today = dt.date.fromisoformat(o.day) if o.day else dt.datetime.now(JST).date()
    gigs, history = load(o.root)
    out = make(gigs, history, today)
    miss = out.get("missing")
    if out.get("none"):
        print(f"{today}: {out['none']}")
    else:
        print(f"{today}: {out['why']}\n---\n{out['text']}\n---\n返信に置くリンク: {out.get('reply') or 'なし'}\n文字数 {rules.weighted_len(out['text'])}/280")
        if out["check_errors"]:
            print("⚠ 点検: " + " / ".join(out["check_errors"]))
    if miss:
        print("情報が足りないライブ（そろえば告知の候補に入る）:\n- " + "\n- ".join(miss))
    if not o.print:
        d = os.path.join(o.root, "post-queue", "drafts")
        os.makedirs(d, exist_ok=True)
        json.dump(out, open(os.path.join(d, f"{today}_x_announce.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
