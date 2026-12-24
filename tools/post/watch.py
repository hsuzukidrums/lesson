#!/usr/bin/env python3
"""投稿が滞った・滞りそうなときに知らせる（AIは使わない・何も投稿しない）。post-queue.yml が投稿のあとに呼ぶ。
知らせは post-queue/alerts.md（Pが読む）。直るまで1日1回くり返し、直れば出ない。
滞った：予定の1時間後に出ていない。滞りそう：5日先までの空き、3日先までのOK待ち。

予約の担当が置く一覧（Dropbox /post-bot/watch/<youtube|tiktok|bilibili>.json。担当が自分の分を丸ごと書き直す）：
  [{"at": "2026-12-28T12:00", "ok": true, "ready": true}, ...]   ← これから出る分。OK待ちは "ok": false、
  動画がまだできていない分は "ready": false（どちらも書かなければ true）"""
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run  # noqa: E402

STATE = os.path.join(run.ROOT, "post-queue", "watch_state.json")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"
TIKTOK = "https://www.tiktok.com/@hironori_suzuki_drums"
BILI = "https://api.bilibili.com/x/web-interface/card?mid=3747595438525427"
LATE = dt.timedelta(hours=1)
NAMES = {"instagram": "インスタ", "facebook": "Facebook", "threads": "Threads", "x": "本人X",
         "youtube": "YouTube", "tiktok": "TikTok", "bilibili": "ビリビリ"}
NONE = "鈴木さんの操作：なし（担当が直す）"


def fetch(url, tries=3):
    """(HTTPの番号, 本文)。つながらなければ (0, "")。"""
    code = 0
    for _ in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            code = e.code
            if code < 500:
                break
        except Exception:  # noqa: BLE001
            code = 0
    return code, ""


def meta_missing(pid):
    """Metaに「その投稿はない」と言われたときだけ True。確かめられないときは False（誤報を出さない）。"""
    import p_meta
    try:
        p_meta._call("GET", f"{p_meta.GRAPH}/{pid}", {"fields": "id", "access_token": p_meta.page_token()}, timeout=30)
    except Exception as e:  # noqa: BLE001
        return bool(re.search(r"does not exist|cannot be loaded", str(e), re.I))
    return False


def store(path):
    """Dropboxの一覧。なければ None。"""
    try:
        v = run.media_mod().read_json(path)
    except Exception:  # noqa: BLE001
        return None
    return v if isinstance(v, list) else None


def say(t, key, sns, msg, todo=NONE):
    run.alert(f"watch|{key}", str(t.date()), f"【{NAMES[sns]}】{msg}。{todo}", t)


def when(s):
    try:
        return run.parse_at(s)
    except (ValueError, TypeError):
        return None


def check_queue(state, items, t):
    """予約・アップ係の分（インスタ・Facebook・Threads・本人X）。"""
    done = run.done_items()
    ok_slots = {(d.get("platform"), d.get("kind"), str(d.get("at", ""))[:16]) for d in done
                if (d.get("result") or {}).get("status") == "posted"}
    for path, it in items:
        at = when(it.get("at"))
        if at and os.path.exists(path) and at + LATE <= t and it.get("platform") in NAMES:
            n = os.path.basename(path)
            say(t, n, it["platform"], f"{at:%m/%d %H:%M}の分が出ていません（予約に残ったまま：{n}）")
    for d in done:
        at, sns = when(d.get("at")), d.get("platform")
        if not at or sns not in NAMES or not dt.timedelta(0) <= t - at <= dt.timedelta(days=3):
            continue
        res = d.get("result") or {}
        slot = (sns, d.get("kind"), str(d.get("at", ""))[:16])
        if res.get("status") != "posted":
            if slot not in ok_slots:
                say(t, f"{sns}_{slot[2]}", sns, f"{at:%m/%d %H:%M}の分が出ていないか、出たか分かりません（{res.get('status')}）")
        elif sns in ("instagram", "facebook") and d.get("kind") != "story" and t - at >= LATE and res.get("id"):
            seen = state.setdefault("seen", {})  # 見つかった投稿は1日1回だけ見直す
            if seen.get(res["id"]) == str(t.date()):
                continue
            if not meta_missing(res["id"]):
                seen[res["id"]] = str(t.date())
            else:
                say(t, f"gone_{res['id']}", sns, f"{at:%m/%d %H:%M}の投稿は記録では出ていますが、実際には見つかりません")


def check_youtube(state, plan, t):
    """予約の一覧にあった動画が、時刻の1時間後に公開で見えるか（oEmbed。YouTubeの枠は使わない）。"""
    exp = state.setdefault("youtube", {})
    if plan is not None:
        now_ids = {x.get("id"): x.get("at") for x in plan if x.get("id")}
        for vid, at in list(exp.items()):  # 予約から消えた先の分は、取り下げ・変更とみなす
            if vid not in now_ids and (when(at) or t) > t:
                del exp[vid]
        for vid, at in now_ids.items():
            if (when(at) or t) > t:
                exp[vid] = at
    for vid, at in list(exp.items()):
        d = when(at)
        if not d or t - d > dt.timedelta(days=3):
            del exp[vid]
        elif t - d >= LATE:
            code, _ = fetch("https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(f"https://youtu.be/{vid}", safe=""))
            if code in (200, 404):
                del exp[vid]
            elif code in (401, 403):
                say(t, f"yt_{vid}", "youtube", f"{d:%m/%d %H:%M}の動画がまだ公開されていません（https://youtu.be/{vid}）")


def count_check(state, key, count, t, hours, label):
    """公開の本数が hours 時間ふえなければ知らせる。取れない状態が1日続いたときも知らせる。"""
    s = state.setdefault(key, {})
    if count is None:
        s.setdefault("blind", t.isoformat(timespec="minutes"))
        if t - when(s["blind"]) >= dt.timedelta(hours=24):
            say(t, f"blind_{key}", key, f"{when(s['blind']):%m/%d %H:%M}から公開ページを確かめられません")
        return
    s.pop("blind", None)
    if s.get("count") is None or count > s["count"]:
        s.update(count=count, since=t.isoformat(timespec="minutes"))
    else:
        s["count"] = count
    since = when(s.get("since"))
    if hours and since and t - since >= dt.timedelta(hours=hours):
        say(t, f"stall_{key}", key, f"{since:%m/%d %H:%M}から新しい投稿が出ていません（公開{label}{count}本のまま）")


def page_count(url, pattern):
    code, body = fetch(url)
    m = re.search(pattern, body) if code == 200 else None
    return int(m.group(1)) if m else None


def bili_slot(t):
    """直近の水曜・土曜20時（決まりの投稿日）で、まる1日たったもの。"""
    for i in range(1, 8):
        d = t.date() - dt.timedelta(days=i)
        if d.weekday() in (2, 5):
            slot = dt.datetime(d.year, d.month, d.day, 20, tzinfo=t.tzinfo)
            if t - slot >= dt.timedelta(hours=24):
                return slot
    return None


def check_bili(state, count, t):
    count_check(state, "bilibili", count, t, 0, "の動画")
    since, slot = when(state["bilibili"].get("since")), bili_slot(t)
    if count is not None and since and slot and since < slot - dt.timedelta(hours=24):
        say(t, "stall_bilibili", "bilibili", f"{slot:%m/%d %H:%M}の回が出ていません（公開の動画{count}本のまま）")


def ahead(t, sns, rows, daily=True, label=""):
    """rows=[(時刻, OKか[, 完成しているか])]。5日先までの空きと、3日先までのOK待ち・未完成。"""
    today = t.date()
    skip = run.skip_days()
    have = {r[0].date() for r in rows}
    gaps = [d for d in (today + dt.timedelta(days=i) for i in range(1, 6)) if daily and d not in have and str(d) not in skip]
    if gaps:
        say(t, f"gap_{sns}{label}", sns, label + "予約がない日：" + "、".join(f"{d:%m/%d}" for d in gaps), "鈴木さんの操作：動画を見せられたらOKの返事")
    soon = [r for r in rows if t <= r[0] and (r[0].date() - today).days <= 3]
    unready = sorted({r[0].date() for r in soon if len(r) > 2 and not r[2]})
    if unready:
        say(t, f"ready_{sns}{label}", sns, label + "動画がまだ完成していない日：" + "、".join(f"{d:%m/%d}" for d in unready))
    wait = sorted({r[0].date() for r in soon if not r[1]})
    if wait:
        say(t, f"ok_{sns}{label}", sns, label + "OK待ちのままの日：" + "、".join(f"{d:%m/%d}" for d in wait), "鈴木さんの操作：OKの返事")


def check_ahead(t, yt_plan, lists):
    for sns in ("youtube", "tiktok", "bilibili"):
        mine = lists.get(sns)
        if mine is None and not (sns == "youtube" and yt_plan is not None):
            continue  # 一覧がまだない担当の分は、空きを言えないので何も言わない
        rows = [(when(x.get("at")), x.get("ok", True), x.get("ready", True)) for x in (mine or [])]
        if sns == "youtube":
            rows += [(when(x.get("at")), True, True) for x in (yt_plan or [])]
        ahead(t, sns, [r for r in rows if r[0]], daily=sns != "bilibili")
    try:
        st = json.load(open(os.path.join(run.HERE, "story_plan.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return
    rows = [(when(f"{d}T19:07"), bool(v.get("ok"))) for d, v in st.items()]
    ahead(t, "instagram", [(a, ok) for a, ok in rows if a], label="ストーリー")


def main():
    t = run.now()
    try:
        state = json.load(open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    before = json.dumps(state, sort_keys=True, ensure_ascii=False)
    yt_plan = store("/post-bot/yt_plan.json")
    lists = {s: store(f"/post-bot/watch/{s}.json") for s in ("youtube", "tiktok", "bilibili")}
    failed = []
    for name, job in (("予約", lambda: check_queue(state, run.load_items(), t)),
                      ("YouTube", lambda: check_youtube(state, yt_plan, t)),
                      ("TikTok", lambda: count_check(state, "tiktok", page_count(TIKTOK, r'"videoCount":(\d+)'), t, 30, "の動画")),
                      ("ビリビリ", lambda: check_bili(state, page_count(BILI, r'"archive_count":(\d+)'), t)),
                      ("先の分", lambda: check_ahead(t, yt_plan, lists))):
        try:
            job()
        except Exception as e:  # noqa: BLE001  1つが壊れても他は見る
            failed.append(name)
            print(f"見張り（{name}）が失敗:", type(e).__name__)
    if failed:
        run.alert("watch|broken", str(t.date()), f"投稿の見張りの一部が動いていません（{'・'.join(failed)}）。{NONE}", t)
    state["seen"] = {k: v for k, v in state.get("seen", {}).items() if v >= str(t.date() - dt.timedelta(days=4))}
    # 動いた印。6時間ごとに書き直すので、1日以上古ければ見張りが止まっている
    state["beat"] = f"{t.date()} {t.hour // 6 * 6:02d}時台"
    if json.dumps(state, sort_keys=True, ensure_ascii=False) != before:
        run.save(STATE, state)


if __name__ == "__main__":
    main()
