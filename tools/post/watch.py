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
import plan  # noqa: E402
import run  # noqa: E402
import table  # noqa: E402

STATE = os.path.join(run.ROOT, "post-queue", "watch_state.json")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"
TIKTOK = "https://www.tiktok.com/@hironori_suzuki_drums"
TIKTOK_LIST = "https://www.tiktok.com/embed/@hironori_suzuki_drums"  # 公開の新しい10本が番号で見える
# 本人が下げた（アーカイブ・削除した）投稿。[{"id": "投稿の番号", "why": "いつ・誰が"}]。ここにある番号は「見つからない」と知らせない
WITHDRAWN = os.path.join(run.ROOT, "post-queue", "withdrawn.json")
BILI = "https://api.bilibili.com/x/web-interface/card?mid=3747595438525427"
LATE = dt.timedelta(hours=1)
LAG = dt.timedelta(hours=24)  # TikTokの公開の本数は、出たあと半日以上おくれて増えることがある（12/24の分は12/25 3時台に反映）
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
    """Metaに「その投稿はない」と言われたら True、見えたら False、確かめられなければ None。"""
    import p_meta
    try:
        p_meta._call("GET", f"{p_meta.GRAPH}/{pid}", {"fields": "id", "access_token": p_meta.page_token()}, timeout=30)
    except Exception as e:  # noqa: BLE001
        print("投稿の確かめ:", type(e).__name__)
        return True if re.search(r"does not exist|cannot be loaded", str(e), re.I) else None
    return False


def known_good(state, sns, done, t):
    """同じ鍵で見える投稿が1本でもあるか。Metaは、読む権限が無いときも「存在しない」と返すので、比べる相手がいないと「消えた」と言えない。"""
    ids = [(d.get("result") or {}).get("id") for d in sorted(done, key=lambda d: str(d.get("at", "")), reverse=True)
           if d.get("platform") == sns and d.get("kind") != "story" and (d.get("result") or {}).get("status") == "posted"]
    return any(meta_missing(i) is False for i in [i for i in ids if i][:6])


def withdrawn():
    """本人が下げた投稿の番号。ファイルが読めなければ空（知らせるほうに倒す）。"""
    try:
        return {str(x["id"]) for x in json.load(open(WITHDRAWN, encoding="utf-8"))}
    except (OSError, ValueError, TypeError, KeyError):
        return set()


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
    good = {}
    down = withdrawn()
    again = {(d.get("platform"), k, d[k]): max(str(e.get("at", "")) for e in done if e.get(k) == d[k] and e.get("platform") == d.get("platform")
                                               and (e.get("result") or {}).get("status") == "posted")
             for d in done for k in ("media", "yt", "text") if d.get(k) and (d.get("result") or {}).get("status") == "posted"}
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
            redone = any(d.get(k) and again.get((sns, k, d[k]), "") > str(d.get("at", "")) for k in ("media", "yt", "text"))
            if slot not in ok_slots and not redone:  # 同じ中身をあとで出し直してあれば、直ったとみなす
                say(t, f"{sns}_{slot[2]}", sns, f"{at:%m/%d %H:%M}の分が出ていないか、出たか分かりません（{res.get('status')}）")
        elif sns in ("instagram", "facebook") and d.get("kind") != "story" and t - at >= LATE and res.get("id") and str(res["id"]) not in down:
            seen = state.setdefault("seen", {})  # 見つかった投稿は1日1回だけ見直す
            if seen.get(res["id"]) == str(t.date()):
                continue
            missing = meta_missing(res["id"])
            if missing is not None:
                state.get("noread", {}).pop(sns, None)
            if missing is None:  # 通信の一時的な失敗では言わない。3時間続いたときだけ
                since = state.setdefault("noread", {}).setdefault(sns, t.isoformat(timespec="minutes"))
                if t - when(since) >= dt.timedelta(hours=3):
                    say(t, f"noread_{sns}", sns, "出した投稿が実際にあるかを確かめられません（記録では出ています）")
            elif not missing:
                seen[res["id"]] = str(t.date())
            elif sns not in good and not good.setdefault(sns, known_good(state, sns, done, t)) or not good[sns]:
                say(t, f"noread_{sns}", sns, "出した投稿を1本も確かめられません（鍵に読む権限がないか、全部消えている）")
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
            if code == 200:
                del exp[vid]
            elif code in (400, 404):
                say(t, f"yt_{vid}", "youtube", f"{d:%m/%d %H:%M}に公開の予定だった動画が見つかりません（https://youtu.be/{vid}。わざと消したなら問題ありません）")
            elif code in (401, 403):
                say(t, f"yt_{vid}", "youtube", f"{d:%m/%d %H:%M}の動画がまだ公開されていません（https://youtu.be/{vid}。わざと取り下げたなら問題ありません）")


def remember(s, plan, t):
    """予約の時刻を覚えておく（一覧は「これから出る分」だけに書き直されるので、過ぎた分はここに残す）。"""
    due = set(s.get("due", []))
    if plan is not None:
        now = {x.get("at") for x in plan if x.get("ok", True) and when(x.get("at"))}
        since = when(s.get("since")) or t
        due = {a for a in due if when(a) <= t or a in now} | {a for a in now if when(a) > since}  # 先の分で一覧から消えたものは、取り下げ・変更とみなす
        s["due"] = sorted(due, key=when)
    return sorted(due, key=when)


def settle(due, n, t, told=None, newest=False):
    """本数が n 本ふえたとき、過ぎた予約を古い順に n 本だけ「出た」とみなす（1日2本のうち1本だけ止まっても気づくため）。
    told（知らせた分の最後の時刻）までは、もう知らせてあるので、数に入れずに外す。
    newest：新しい順に外す。一覧で出てすぐ分かるときに使う。古い順だと、1本抜けても次の動画が穴をうめ、抜けに気づけない。"""
    past = [a for a in due if when(a) <= t and not (told and when(a) <= told)]
    return (past[:max(0, len(past) - n)] if newest else past[n:]) + [a for a in due if when(a) > t]


def tiktok_ids():
    """公開の一覧にある動画の番号（新しい順）。読めなければ None。"""
    code, body = fetch(TIKTOK_LIST)
    m = re.search(r'id="__FRONTITY_CONNECT_STATE__"[^>]*>(.*?)</script>', body, re.S) if code == 200 else None
    try:
        todo, found = [json.loads(m.group(1))], []
        while todo and not found:
            o = todo.pop()
            if isinstance(o, dict):
                found = o.get("videoList") or []
                todo += o.values()
            elif isinstance(o, list):
                todo += o
        ids = [str(v["id"]) for v in found if str(v.get("id", "")).isdigit() and not v.get("privateItem")]
    except (AttributeError, ValueError, TypeError, KeyError):
        ids = []
    print(f"TikTokの公開の一覧：{len(ids)}本（{code}）")
    return ids or None


def uploaded(vid):
    """番号に入っている、アップした時刻。"""
    return int(vid) >> 32


def new_videos(known, ids, t=None):
    """前に見ていない番号のうち、見たことのある動画より前（新しい側）にあるものの数。
    後ろに増えた分は、消したときに古い動画がくり上がったものなので数えない。
    40日より前にアップした番号も数えない（古い動画を先頭に固定・公開に戻したもの。TikTokの予約は30日先まで）。"""
    old = t.timestamp() - 40 * 86400 if t else 0
    last = max((i for i, v in enumerate(ids) if v in known), default=len(ids))
    return sum(1 for v in ids[:last] if v not in known and not 0 < uploaded(v) < old)


def count_check(state, key, count, t, hours, label, plan=None, ids=None):
    """予約の時刻から丸1日たっても公開の本数がふえなければ知らせる（hours=0 は本数を覚えるだけ）。
    予約の一覧がないときは hours 時間ふえなければ知らせる。取れない状態が1日続いたときも知らせる。
    ids（公開の一覧の番号）が一度でも読めたあとは、本数ではなく新しい番号で「出た」を数える（本数は何日もおくれることがある）。
    そのあと一覧が読めない間は何も「出た」にしない（二重に数えて、止まりを見落とさないため）。"""
    s = state.setdefault(key, {})
    due = remember(s, plan, t) if hours else []
    if count is None and ids:
        count = s.get("count") or 0
    if count is None:
        s.setdefault("blind", t.isoformat(timespec="minutes"))
        if t - when(s["blind"]) >= dt.timedelta(hours=24):
            say(t, f"blind_{key}", key, f"{when(s['blind']):%m/%d %H:%M}から公開ページを確かめられません")
        return
    s.pop("blind", None)
    by_ids = bool(ids) or "ids" in s
    if by_ids:
        s["count"] = count  # 表示に使うだけ
        s.pop("low", None)
        if ids:
            known = s.get("ids")
            n = new_videos(set(known), ids, t) if known is not None else 0  # 初回は覚えるだけ
            if n:
                due = settle(due, n, t, when(s.get("told")), newest=True)
            if n or known is None:
                s["since"] = t.isoformat(timespec="minutes")
            s["ids"] = (ids + [v for v in known or [] if v not in ids])[:200]
    elif s.get("count") is None or count > s["count"]:
        due = settle(due, count - s["count"] if s.get("count") is not None else len(due), t, when(s.get("told")))
        s.update(count=count, since=t.isoformat(timespec="minutes"))
        s.pop("low", None)
    elif count == s["count"]:
        s.pop("low", None)
    else:  # 古い数が混ざって返ることがある。丸1日ずっと少ないときだけ、消した分とみなして数を下げる（since はそのまま）
        s.setdefault("low", t.isoformat(timespec="minutes"))
        if t - when(s["low"]) >= dt.timedelta(hours=24):
            s["count"] = count
            s.pop("low")
    since = when(s.get("since"))
    if not hours or not since:
        return
    s["due"] = due
    if not due:
        s.pop("due")
    late = [when(a) for a in due if when(a) <= t - LAG]
    if late:
        s["told"] = max(late).isoformat(timespec="minutes")
        unread = "。公開の一覧は今読めていません" if by_ids and not ids else ""
        say(t, f"stall_{key}", key, f"{max(late):%m/%d %H:%M}までの予約のうち{len(late)}本が、丸1日たっても出たと確かめられません（公開{label}{count}本{unread}。出た動画を消したときも、この知らせが出ることがあります）")
    elif plan is None and not due and t - since >= dt.timedelta(hours=hours):  # 予約の一覧がないときは本数だけで見る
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


def ahead(t, sns, rows, daily=True):
    """rows=[(時刻, OKか[, 完成しているか])]。5日先までの空きと、3日先までのOK待ち・未完成。"""
    today = t.date()
    skip = run.skip_days()
    have = {r[0].date() for r in rows}
    gaps = [d for d in (today + dt.timedelta(days=i) for i in range(1, 6)) if daily and d not in have and str(d) not in skip]
    if gaps:
        say(t, f"gap_{sns}", sns, "予約がない日：" + "、".join(f"{d:%m/%d}" for d in gaps), "鈴木さんの操作：動画を見せられたらOKの返事")
    soon = [r for r in rows if t <= r[0] and (r[0].date() - today).days <= 3]
    unready = sorted({r[0].date() for r in soon if len(r) > 2 and not r[2]})
    if unready:
        say(t, f"ready_{sns}", sns, "動画がまだ完成していない日：" + "、".join(f"{d:%m/%d}" for d in unready))
    wait = sorted({r[0].date() for r in soon if not r[1]})
    if wait:
        say(t, f"ok_{sns}", sns, "OK待ちのままの日：" + "、".join(f"{d:%m/%d}" for d in wait), "鈴木さんの操作：OKの返事")


def check_ahead(t, yt_plan, lists):
    for sns in ("youtube", "tiktok", "bilibili"):
        mine = lists.get(sns)
        if mine is None and not (sns == "youtube" and yt_plan is not None):
            continue  # 一覧がまだない担当の分は、空きを言えないので何も言わない
        rows = [(when(x.get("at")), x.get("ok", True), x.get("ready", True)) for x in (mine or [])]
        if sns == "youtube":
            rows += [(when(x.get("at")), True, True) for x in (yt_plan or [])]
        ahead(t, sns, [r for r in rows if r[0]], daily=sns != "bilibili")


def read_file(name):
    try:
        return json.load(open(os.path.join(run.ROOT, "post-queue", name), encoding="utf-8"))
    except (OSError, ValueError):
        return None


def check_table(state, yt_plan, lists, t):
    """日付×出す先の表を6時間ごとに作り直す。3日先までの「OK済みなのに入っていない」は知らせる。"""
    slot = f"{t.date()} {t.hour // 6}"
    if state.get("table") == slot:
        return
    media = run.media_mod()
    fb_plan = media.read_json("/post-bot/fb_plan.json")

    def has_video(e):
        paths = [e["src"]] if str(e.get("src", "")).startswith("/sns_queue/") else [f"/sns_queue/fb/{e.get('yt')}.{x}" for x in ("mp4", "mov")]
        return str(e.get("date", "")) <= str(t.date() + dt.timedelta(days=14)) and any(media.exists(p) for p in paths)

    text, missing, unbooked = table.build(t, run.done_items() + [it for _, it in run.load_items()], yt_plan, lists, fb_plan,
                                has_video, read_file("ok_pending.json"))
    with open(os.path.join(run.ROOT, "post-queue", "yoyaku_hyo.md"), "w", encoding="utf-8") as f:
        f.write(text)
    soon = str(t.date() + dt.timedelta(days=3))
    for who, sns in (("FB・Threads", "facebook"), ("TikTok", "tiktok")):
        m = [f"{d[5:].replace('-', '/')} {h}時" for d, w, h in missing if w == who and d <= soon]
        if m:
            say(t, f"table_{sns}", sns, f"{who}に、OK済みの動画が入っていない枠があります：" + "、".join(m))
    names = dict(table.COLS)
    for sns, head in (("youtube", "yt"), ("tiktok", "tt"), ("instagram", "ig"), ("x", "x")):
        m = [f"{d[5:].replace('-', '/')} {names.get(c, c)}" for d, c in unbooked if c.startswith(head) and str(t.date()) < d <= soon]
        if m:
            say(t, f"table_book_{sns}", sns, "OK済みなのに、まだ予約していない枠があります：" + "、".join(m))
    state["table"] = slot


def check_plan(state, yt_plan, lists, t):
    """今の予定の全部を6時間ごとに Dropbox へ書く（動画編集アプリのOK待ちの表が読む）。
    一覧が1つでも読めないときは書かない。空きに見えて、同じ枠に二重に入るため（アプリは24時間より古いと止まる）。"""
    slot = f"{t.date()} {t.hour // 6}"
    if state.get("plan") == slot or yt_plan is None or lists.get("youtube") is None or lists.get("tiktok") is None:
        return
    media = run.media_mod()
    fb_plan = media.read_json("/post-bot/fb_plan.json")
    if not isinstance(fb_plan, list):
        return
    media.write_json(plan.PATH, plan.build(t, run.done_items(), [it for _, it in run.load_items()], yt_plan, lists, fb_plan,
                                           read_file("ok_pending.json")))
    state["plan"] = slot


def main():
    t = run.now()
    try:
        state = json.load(open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    before = json.dumps(state, sort_keys=True, ensure_ascii=False)
    yt_plan = store("/post-bot/yt_plan.json")
    stamps = [when(x.get("checked")) for x in yt_plan or [] if when(x.get("checked"))]
    if stamps and t - max(stamps) > dt.timedelta(hours=36):  # 一覧は毎日2回書き直す。古い一覧で「予約がない」と言わない
        say(t, "yt_plan_old", "youtube", f"予約の一覧が{max(stamps):%m/%d %H:%M}から新しくなっていません（空きを確かめられません）")
        yt_plan = None
    lists = {s: store(f"/post-bot/watch/{s}.json") for s in ("youtube", "tiktok", "bilibili")}
    failed = []
    for name, job in (("予約", lambda: check_queue(state, run.load_items(), t)),
                      ("YouTube", lambda: check_youtube(state, yt_plan, t)),
                      ("TikTok", lambda: count_check(state, "tiktok", page_count(TIKTOK, r'"videoCount":(\d+)'), t, 30, "の動画", lists["tiktok"], tiktok_ids())),
                      ("ビリビリ", lambda: check_bili(state, page_count(BILI, r'"archive_count":(\d+)'), t)),
                      ("先の分", lambda: check_ahead(t, yt_plan, lists)),
                      ("表", lambda: check_table(state, yt_plan, lists, t)),
                      ("予定の一覧", lambda: check_plan(state, yt_plan, lists, t))):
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
