#!/usr/bin/env python3
"""予約・アップ係（AIを使わない。GitHub Actions が10分おきに動かす）。

post-queue/items/*.json に置いた「鈴木さんのOK済みの投稿」を、決めた時刻になったら1回だけ出す。
出したら結果を書き足して post-queue/done/ に移す（二度出さない）。

使い方:
  python3 tools/post/run.py              # 時刻が来たものを投稿
  python3 tools/post/run.py --check      # 投稿はせず、全件の決まりごとの点検だけ（鍵がなくても動く）
  python3 tools/post/run.py --dry-run    # 時刻が来たものを、送らずに表示だけ

1件のJSONの形（くわしくは tools/post/README.md）:
  {"platform": "instagram", "kind": "reel", "at": "2026-12-16T10:00",
   "caption": "...", "media": "/sns_queue/xxx.mp4", "ok": "鈴木さんOKのメッセージid など"}
"""
import datetime as dt, glob, json, os, re, shutil, sys, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import rules  # noqa: E402
from errors import NotSent, Rejected  # noqa: E402

JST = dt.timezone(dt.timedelta(hours=9))
LATE_LIMIT = dt.timedelta(hours=6)   # 6時間以上遅れたものは自動では出さない（古い告知の誤爆を防ぐ）
ITEMS = os.path.join(ROOT, "post-queue", "items")
DONE = os.path.join(ROOT, "post-queue", "done")
LEDGER = "/post-bot/posted.json"  # Dropbox。出し始めた・出した予約の名前（二重投稿の防止）


def now():
    return dt.datetime.now(JST)


def parse_at(s):
    t = dt.datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=JST)


BROKEN = {}  # 読めなかった予約ファイル {名前: 理由}。ほかの予約は止めない
WAIT_STEP = 300  # 待つ間に予約を読み直す間隔（秒）
RETRY_GAP = dt.timedelta(minutes=15)  # やり直しの間隔
RETRY_MAX = 2  # 投稿の送信より前の失敗だけ、この回数までやり直す


def load_items():
    out = []
    BROKEN.clear()
    for p in sorted(glob.glob(os.path.join(ITEMS, "*.json"))):
        try:
            with open(p, encoding="utf-8") as f:
                it = json.load(f)
            if not isinstance(it, dict):
                raise ValueError("予約の形ではない")
        except (OSError, ValueError) as e:
            BROKEN[os.path.basename(p)] = type(e).__name__
            continue
        out.append((p, it))
    return out


def adapter(platform):
    if platform == "instagram":
        import p_meta; return p_meta.instagram
    if platform == "facebook":
        import p_meta; return p_meta.facebook
    if platform == "threads":
        import p_meta; return p_meta.threads
    if platform == "x":
        import p_x; return p_x.post
    raise ValueError(f"未対応のSNS: {platform}")


NEED = {
    "instagram": ["DROPBOX_REFRESH_TOKEN"],   # ページの鍵は Dropbox の meta.json から読む
    "facebook": ["DROPBOX_REFRESH_TOKEN"],
    "threads": ["DROPBOX_REFRESH_TOKEN"],     # Threads の鍵は Dropbox の threads_token.json か THREADS_TOKEN
    "x": ["SUZUKI_X_ACCESS_TOKEN"],
}


def missing_keys(it):
    need = list(NEED.get(it["platform"], []))
    if it["platform"] == "x" and it.get("kind") == "text":
        pass
    elif it["platform"] == "x":
        need.append("DROPBOX_REFRESH_TOKEN")
    return [k for k in need if not os.environ.get(k)]


ALERTS = os.path.join(os.path.dirname(DONE), "alerts.md")
ALERT_STATE = os.path.join(os.path.dirname(DONE), "alert_state.txt")  # 「name|種類」を1行ずつ（予約ファイルは書き換えない。gitattributesで行を足し合わせる）


def alert(name, kind, msg, t):
    """Pが読む知らせを1件につき1回だけ alerts.md に書く。印は別ファイルに持つ（人が直した予約ファイルを巻き戻さないため）。
    新しく書いたときは True。"""
    key = f"{name}|{kind}"
    try:
        seen = set(open(ALERT_STATE, encoding="utf-8").read().split("\n"))
    except OSError:
        seen = set()
    if key in seen:
        return
    try:
        with open(ALERTS, "a", encoding="utf-8") as f:
            f.write(f"- {t:%m/%d %H:%M} {name}：{msg}\n")
        with open(ALERT_STATE, "a", encoding="utf-8") as f:
            f.write(key + "\n")
    except OSError:
        pass
    return True


def ledger_result(entry):
    """台帳の記録から done に残す形を作る。posted なら fb_sync が印を付けられるよう id を直下に置く。"""
    if entry.get("state") == "posted":
        return {"status": "posted", "id": entry.get("id"), "posted_at": entry.get("at"), "from_ledger": True}
    return {"status": "already_in_ledger", "ledger": entry}


def maybe_out(r):
    """出た、または出たかもしれない結果か。断られた・送る前の失敗（sent: no）は含めない。"""
    if r.get("status") == "posted" or r.get("status") == "already_in_ledger":
        return not (r.get("ledger") or {}).get("state") == "failed"
    return r.get("status") == "error" and r.get("sent") != "no"


def same_as(name, it, t):
    """同じSNS・同じ種類で、同じ動画・画像（文だけの投稿は同じ文）を60日以内（文は7日以内）に出していれば、その予約の名前。
    ストーリーと本人Xの告知は、くり返すのが決まりなので見ない。わざと出すときは again: true。"""
    kind = it.get("kind")
    if it.get("again") or it.get("announce") or kind == "story":
        return None
    key = "media" if it.get("media") else "text"
    days = 60 if key == "media" else 7
    for p in glob.glob(os.path.join(DONE, "*.json")):
        n = os.path.basename(p)
        if n == name:
            continue
        try:
            d = json.load(open(p, encoding="utf-8"))
            if (d.get("platform"), d.get("kind")) != (it.get("platform"), kind) or not maybe_out(d.get("result") or {}):
                continue
            same = (d.get(key) == it.get(key) and bool(it.get(key))) or bool(it.get("yt") and d.get("yt") == it.get("yt"))
            if same and t - parse_at(d["at"]) <= dt.timedelta(days=days):
                return n
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return None


def alert_new(title, found, t, who="preview"):
    """found: [(印のキー, 文)]。まだ知らせていないものだけを1行にまとめて書く。"""
    try:
        seen = set(open(ALERT_STATE, encoding="utf-8").read().split("\n"))
    except OSError:
        seen = set()
    new = [(k, m) for k, m in found if k not in seen]
    if not new:
        return
    try:
        with open(ALERTS, "a", encoding="utf-8") as f:
            f.write(f"- {t:%m/%d %H:%M} {who}：{title}" + "／".join(m for _, m in new)[:900] + "\n")
        with open(ALERT_STATE, "a", encoding="utf-8") as f:
            f.write("".join(k + "\n" for k, _ in new))
    except OSError:
        pass


def save(path, item):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(item, f, ensure_ascii=False, indent=1)
        f.write("\n")


def done_items():
    out = []
    for pth in glob.glob(os.path.join(DONE, "*.json")):
        try:
            out.append(json.load(open(pth, encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return out


def read_plan():
    """FB・Threadsの予定表。読めないときは None。"""
    try:
        plan = media_mod().read_json("/post-bot/fb_plan.json")
        return plan if isinstance(plan, list) else None
    except Exception:  # noqa: BLE001
        return None


def skip_days():
    """わざと空ける日（post-queue/skip_days.json に ["2026-12-30"] の形）。"""
    try:
        return set(json.load(open(os.path.join(ROOT, "post-queue", "skip_days.json"), encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def gap(t, title, days, kind):
    """days: [(日付, 表示)]。同じ日は1回だけ知らせ、まだ空いていれば前の日にもう1回。"""
    eve = t.date() + dt.timedelta(days=1)
    alert_new(title, [(f"gap_{kind}|{d}|eve" if d == eve else f"gap_{kind}|{m}", m) for d, m in days], t, who="予定の空き")


def horizon(items, t):
    """7日先まで日ごとの本数を数え、足りない日があればPに知らせる（1日1回）。出し終わった予約（done）も数える。"""
    today = t.date()
    skip = skip_days()
    days = [today + dt.timedelta(days=i) for i in range(1, 8)]
    days = [d for d in days if str(d) not in skip]
    rows = [it for _, it in items] + done_items()
    reels = {str(it.get("at", ""))[:10] for it in rows
             if it.get("platform") == "instagram" and it.get("kind") == "reel"}
    missing = [d for d in days if str(d) not in reels]
    last_reel = max(reels) if reels else ""
    # 知らせるのは5日以内の空きと、後ろに予約があるのに抜けている日だけ（残りはログに出すだけ）
    short = [f"{d:%m/%d}" for d in missing if (d - today).days <= 5 or str(d) < last_reel]
    if missing:
        print("インスタの通常リールがまだない日:", "、".join(f"{d:%m/%d}" for d in missing))
    gap(t, "インスタの通常リールがまだない日：", [(d, f"{d:%m/%d}") for d in missing if f"{d:%m/%d}" in short], "reel")
    plan = read_plan()
    if plan is not None:
        short = []
        for d in days:
            n = sum(1 for e in plan if e.get("date") == str(d))
            if n < 3:
                short.append((d, f"{d:%m/%d}（{n}本）"))
        gap(t, "FB・Threadsの予定表が1日3本に足りない日：", short, "fb")
    xq = os.path.join(ROOT, "x-queue")  # 本人Xの動画は毎日ではないので、最後の日付だけを見る
    try:
        ds = [dt.date.fromisoformat(n) for n in os.listdir(xq) if len(n) == 10 and n[4] == "-"]
        last = max(ds) if ds else today - dt.timedelta(days=1)
    except (OSError, ValueError):
        last = None
    if last is not None and (last - today).days < 5:
        alert("horizon_本人Xのライブ映像", str(today), f"本人Xのライブ映像の予定が残り{max((last - today).days, 0)}日です（{last} まで）", t)

    live_info(t)


def live_info(t):
    """30日以内のライブで時刻か料金が空のものを知らせる（ライブ1本につき1回。ほかのライブが終わっても、くり返さない）。"""
    try:
        with open(os.path.join(ROOT, "announce", "gigs.json"), encoding="utf-8") as f:
            gigs = json.load(f)["gigs"]
        end = str(t.date() + dt.timedelta(days=30))
        bad = sorted((str(g.get("date") or ""), str(g.get("venue") or "")) for g in gigs
                     if g.get("announce", True) and str(t.date()) <= str(g.get("date") or "") <= end
                     and not (g.get("start") and g.get("price")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return
    alert_new("時刻か料金が未入力のライブ（30日以内）：", [(f"liveinfo|{d}|{v}", f"{d[5:7]}/{d[8:]} {v}") for d, v in bad], t, who="horizon_ライブ情報")


def old_live_info(it):
    """インスタの文の UPCOMING SHOWS が、今のライブの一覧から作る文と違えば True（自動では書き換えない）。"""
    cap = it.get("caption") or ""
    if it.get("platform") != "instagram" or "UPCOMING SHOWS" not in cap:
        return False
    try:
        sys.path.insert(0, os.path.join(ROOT, "tools", "announce"))
        import captions
        now_block = captions.block_en(captions.load(), parse_at(it["at"]).date())
        had = cap.split("UPCOMING SHOWS", 1)[1].split("\n", 1)[1].split("\n\n#")[0]
        return " ".join(had.split()) != " ".join(now_block.split())
    except Exception:  # noqa: BLE001
        return False


def x_text_ng(folder, day, kind):
    """x-queue の文を、出す前の点検（sendmark.ng）に通す。"""
    try:
        sys.path.insert(0, os.path.join(ROOT, "tools", "x"))
        import sendmark

        def read(n):
            p = os.path.join(folder, n)
            return open(p, encoding="utf-8").read() if os.path.exists(p) else None
        return sendmark.ng(day, kind, read("text.txt"), read("reply.txt"))
    except Exception:  # noqa: BLE001
        return []


def preview(items, t):
    """18時以降：翌日の分（予約・FBの予定表・ストーリー・本人X）で足りないものを1日1回まとめて知らせる。"""
    if t.hour < 18:
        return
    d = str(t.date() + dt.timedelta(days=1))
    bad = []  # (印のキー, 文)

    def add(key, msg):
        bad.append((f"preview_{d}|{key}", msg))
    queued = {os.path.basename(p) for p, _ in items}

    def has(path):  # True / False。確かめられないときは True（誤報を出さない）
        try:
            return media_mod().exists(path)
        except Exception:  # noqa: BLE001
            return True
    for p, it in items:
        if str(it.get("at", ""))[:10] != d:
            continue
        errs = rules.check(it)
        if not errs and old_live_info(it):
            add(os.path.basename(p) + "|live", f"{os.path.basename(p)}：ライブ情報が今の一覧と違う")
        if errs:
            add(os.path.basename(p) + "|ng", f"{os.path.basename(p)}：決まりに合わない（{errs[0][:60]}）")
        elif it.get("media") and "://" not in it["media"] and not has(it["media"]):
            add(os.path.basename(p) + "|media", f"{os.path.basename(p)}：動画・画像がDropboxにない")
    plan = read_plan()
    if plan is None:
        add("read_plan", "FBの予定表を読めない（次の回にもう一度見る）")
    else:
        for e in plan:
            item = f"{d}_{str(e.get('time', '')).replace(':', '')}_facebook_{e.get('yt')}.json"
            if e.get("date") != d or e.get("fb_video") or item in queued:  # 予約になった枠は上で見ている
                continue
            src = e.get("src") or ""
            paths = [f"/sns_queue/fb/{e.get('yt')}.{x}" for x in ("mp4", "mov")] + ([src] if src.startswith("/sns_queue/") else [])
            if not any(has(x) for x in paths):
                add(item, f"FB {e.get('time')} {e.get('yt')}：動画がDropboxにない")
    try:
        cfg = json.load(open(os.path.join(ROOT, "post-queue", "fb_sync.json"), encoding="utf-8"))
        if cfg.get("story") and d not in skip_days():
            st = json.load(open(os.path.join(HERE, "story_plan.json"), encoding="utf-8")).get(d)
            # 予定がない日は知らせない（ストーリーの再利用は12/27で終わり。2026-12-25 鈴木さん）
            if st and (not st.get("ok") or (st.get("media") and not st.get("checked"))):
                add("story_ok", "ストーリーの予定にOKか確認の印がない")
            elif st and st.get("media") and not has(st["media"]):
                add("story_media", "ストーリーの動画がDropboxにない")
    except (OSError, ValueError):
        add("story_read", "ストーリーの予定を読めない")
    for sub, files in ((d, ("video.mp4", "text.txt")), (d + "-noon", ("text.txt",))):
        folder = os.path.join(ROOT, "x-queue", sub)
        if os.path.isdir(folder):
            miss = [f for f in files if not os.path.exists(os.path.join(folder, f))]
            if miss:
                add("x_" + sub, f"本人X {sub}：{'、'.join(miss)} がない")
            else:
                errs = x_text_ng(folder, d, "text" if sub.endswith("-noon") else "video")
                if errs:
                    add("x_ng_" + sub, f"本人X {sub}：文が決まりに合わない（{errs[0][:60]}）")
    alert_new(f"明日（{d[5:7]}/{d[8:]}）の分で足りないもの：", bad, t)


def end_of_day(items, t):
    """21時以降：今日の予定と出た記録を比べ、足りないものを1行で知らせる（1件1回）。"""
    if t.hour < 21:
        return
    d = str(t.date())
    bad = []  # (印のキー, 文)

    def add(key, msg):
        bad.append((f"eod_{d}|{key}", msg))

    def past(at):  # 予定の時刻を30分過ぎたか
        try:
            return parse_at(at) <= t - dt.timedelta(minutes=30)
        except (ValueError, TypeError):
            return True
    queued = {os.path.basename(p): it for p, it in items if str(it.get("at", ""))[:10] == d}
    told = []  # 失敗をもう知らせた投稿

    def report(n, msg):
        if any(f"{n}|{k}" in seen for k in TOLD_KINDS):
            told.append(n)
        else:
            add(n, msg)
    try:
        seen = set(open(ALERT_STATE, encoding="utf-8").read().split("\n"))
    except OSError:
        seen = set()
    done = {}
    for p in glob.glob(os.path.join(DONE, f"{d}_*.json")):
        try:
            done[os.path.basename(p)] = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            done[os.path.basename(p)] = {}
    for n, it in sorted(queued.items()):
        if past(it.get("at")):
            report(n, f"{n}：まだ出ていない")
    for n, it in sorted(done.items()):
        if (it.get("result") or {}).get("status") != "posted":
            report(n, f"{n}：出ていないか、出たか分からない")
    skipped = d in skip_days()
    try:
        cfg = json.load(open(os.path.join(ROOT, "post-queue", "fb_sync.json"), encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    if not skipped:
        if cfg.get("facebook"):
            plan = read_plan()
            if plan is None:
                add("plan", "FBの予定表を読めないので、FBは確かめられていない")
            for e in plan or []:
                hhmm = str(e.get("time", ""))
                name = f"{d}_{hhmm.replace(':', '')}_facebook_{e.get('yt')}.json"
                if e.get("date") == d and not e.get("fb_video") and name not in queued and name not in done and past(f"{d}T{hhmm}"):
                    add(name, f"FB {hhmm} {e.get('yt')}：出した記録がない")
        if cfg.get("story"):
            try:
                st = json.load(open(os.path.join(HERE, "story_plan.json"), encoding="utf-8")).get(d)
            except (OSError, ValueError):
                st = None
                add("story_read", "ストーリーの予定を読めない")
            name = f"{d}_1907_instagram_story.json"
            if st and name not in queued and name not in done:
                add(name, "インスタのストーリー：出した記録がない")
        if not any(it.get("platform") == "instagram" and it.get("kind") == "reel" for it in [*queued.values(), *done.values()]):
            add("reel", "インスタの通常リール：今日の分がない")
        announced = any("_x_announce" in n for n in [*queued, *done])
        for sub_, label in ((d, "本人Xの動画"), (d + "-noon", "本人Xの告知")):
            folder = os.path.join(ROOT, "x-queue", sub_)
            if sub_.endswith("-noon") and announced:
                continue
            if os.path.isdir(folder) and not os.path.exists(os.path.join(folder, "posted.json")):
                add("x_" + sub_, f"{label}：出した記録がない")
    try:
        draft = json.load(open(os.path.join(ROOT, "post-queue", "drafts", f"{d}_x_announce.json"), encoding="utf-8"))
        if not draft.get("none") and not any("_x_announce" in n for n in [*queued, *done]) \
                and not os.path.exists(os.path.join(ROOT, "x-queue", d + "-noon", "posted.json")):
            add("announce_wait", "本人Xの告知がOK待ちのままで、出ていない")
    except (OSError, ValueError):
        pass
    if bad and told:
        add("told", f"ほかに知らせ済み{len(told)}件")
    alert_new(f"{d[5:7]}/{d[8:]}の分で出ていないもの：", bad, t, who="今日の確かめ")
    ran = f"eod_ran|{d}"
    if ran not in seen:
        with open(ALERT_STATE, "a", encoding="utf-8") as f:
            f.write(ran + "\n")


TOLD_KINDS = ("error", "ng", "late", "skipped", "stuck", "write", "ledger", "check", "twin", "nokey", "broken", "samename")


def end_of_day_missed(items, t):
    """前の日の21時以降に一度も確かめていなければ、次の日の最初の回に前の日の分を確かめる。"""
    y = t.date() - dt.timedelta(days=1)
    try:
        if f"eod_ran|{y}" in open(ALERT_STATE, encoding="utf-8").read().split("\n"):
            return
    except OSError:
        return  # 印のファイルがまだない：比べようがない
    end_of_day(items, dt.datetime.combine(y, dt.time(23, 59), tzinfo=t.tzinfo))


FB_CHECKED = "fb_status"  # alert_state.txt の印の頭


def fb_status(t):
    """FBに出した動画が、FBの中で本当に見られる形になったかを読むだけ（投稿はしない）。
    出して30分〜3日の動画だけ。ready になったら印を付けて二度と聞かない。"""
    try:
        seen = set(open(ALERT_STATE, encoding="utf-8").read().split("\n"))
    except OSError:
        seen = set()
    ok = []
    until = now() + dt.timedelta(minutes=2)  # 返事が遅いときは、残りを次の回に回す
    for p in sorted(glob.glob(os.path.join(DONE, "*_facebook_*.json"))):
        name = os.path.basename(p)
        try:
            d = json.load(open(p, encoding="utf-8"))
            r = d.get("result") or {}
            if d.get("kind") != "video" or r.get("status") != "posted" or not r.get("id"):
                continue
            age = t - parse_at(r["posted_at"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if f"{name}|{FB_CHECKED}" in seen or not dt.timedelta(minutes=30) <= age <= dt.timedelta(days=3):
            continue
        if now() > until:
            break
        try:
            import p_meta
            s = p_meta.video_status(r["id"])
        except Exception as e:  # noqa: BLE001
            print(f"FBの動画の様子を読めない {name}（{type(e).__name__}）")
            if age > dt.timedelta(hours=6):
                alert(name, "fb_unread", "FBに渡しましたが、見られる形になったか6時間たっても確かめられません。ページで確かめてください", t)
            continue
        if s == "ready":
            ok.append(f"{name}|{FB_CHECKED}")
        elif s in ("error", "expired"):
            alert(name, "fb_error", "FBの中で動画の処理に失敗しました。ページに出ていません。出し直しが要ります（自動では出し直しません）", t)
            ok.append(f"{name}|{FB_CHECKED}")
        elif age > dt.timedelta(hours=2):
            alert(name, "fb_slow", "FBの動画の処理が2時間たっても終わっていません。ページで確かめてください", t)
    if ok:
        with open(ALERT_STATE, "a", encoding="utf-8") as f:
            f.write("".join(k + "\n" for k in ok))


def space_check(t):
    try:
        r = media_mod().space_ratio()
    except Exception as e:  # noqa: BLE001
        print("Dropboxの容量を確かめられなかった:", type(e).__name__)
        return
    if r > 0.9:
        alert("dropbox", f"{t.date()}-full", f"【急ぎ】Dropboxの使用が{int(r * 100)}%です。満杯になると全部の投稿が止まります。空ける必要があります", t)
    elif r > 0.8:
        alert("dropbox", str(t.date()), f"Dropboxの使用が{int(r * 100)}%です。いっぱいになると投稿用の動画が置けなくなります", t)


def main():
    check = "--check" in sys.argv
    dry = "--dry-run" in sys.argv
    items = load_items()
    if not check and not dry:
        for f in (horizon, preview):
            try:
                f(items, now())
            except Exception as e:  # noqa: BLE001
                print(f"{f.__name__} を確かめられなかった:", type(e).__name__)
        space_check(now())
    problems = 0
    broken_new = 0
    for name, why in sorted(BROKEN.items()):
        problems += 1
        print(f"NG {name}: 予約ファイルが読めない（{why}）")
        if not check and not dry and alert(name, "broken", "予約ファイルが壊れていて読めないので、この1件は出ません。直す必要があります", now()):
            broken_new += 1
    for path, it in items:
        errs = rules.check(it)
        if errs:
            problems += 1
            print(f"NG {os.path.basename(path)}: " + " / ".join(errs))
        elif check:
            print(f"OK {os.path.basename(path)}  {it['at']} {it['platform']} {it.get('kind', '')}")
    if check:
        print(f"{len(items) + len(BROKEN)}件中 NG {problems}件")
        sys.exit(1 if problems else 0)
    failed, used, failed_media = broken_new, set(), set()
    failed += process(items, dry, used, failed_media)
    # GitHub の定期実行は10分おきの予定でも40分ほどあくことがある。
    # --wait N のときは、時刻が来ているものを先に出したあと、N分以内に時刻が来る予約があれば
    # その時刻まで1回だけ待ち、出す直前に GitHub の最新の予約を読み直して出す（待つ間に消した・直した予約が効く）
    if "--wait" in sys.argv and not dry:
        lim = int(sys.argv[sys.argv.index("--wait") + 1])
        end, cur = now() + dt.timedelta(minutes=lim), items
        while True:
            soon = [parse_at(it["at"]) for p, it in cur if os.path.exists(p) and not rules.check(it)
                    and now() < parse_at(it["at"]) <= end]
            if not soon:
                break
            wait = (min(soon) - now()).total_seconds()
            print(f"{min(soon):%H:%M} の予約まで {int(wait // 60)}分待ちます", flush=True)
            time.sleep(min(max(0, wait) + 5, WAIT_STEP))  # 途中で足した早い予約を拾えるよう、5分ごとに読み直す
            fresh = reload_from_origin()
            if fresh is None:  # 読めない：古い予約では出さない。予約の時刻を過ぎていれば次の回へ
                if now() >= min(soon):
                    print("最新の予約を読めないので、待った分は出さずに次の回へ")
                    break
                continue
            cur = fresh
            failed += process(cur, dry, used, failed_media)
            try:  # 9:00の投稿などを待つ間（最大65分）も、アプリで押した告知のOKを拾う
                sys.path.insert(0, os.path.join(ROOT, "tools", "announce"))
                import appok
                appok.run(ROOT, now(), media_mod())
                cur = load_items()
            except Exception as e:  # noqa: BLE001
                print("告知のOKを確かめられなかった:", type(e).__name__)
    if not dry:
        try:
            end_of_day_missed(load_items(), now())
            end_of_day(load_items(), now())
        except Exception as e:  # noqa: BLE001
            print("今日の分を確かめられなかった:", type(e).__name__)
        try:  # 投稿が全部終わってから見る（FBの返事が遅くても投稿を待たせない）
            fb_status(now())
        except Exception as e:  # noqa: BLE001
            print("FBの動画の様子を確かめられなかった:", type(e).__name__)
    cleanup(used, failed_media)
    sys.exit(1 if failed else 0)


def reload_from_origin():
    """1回目に出した分の記録をコミットし、git pull --rebase で最新の main に乗ってから予約を読み直す。
    待つ間に消された予約は消え、直された予約は新しい中身になる。失敗したら None（待った分は出さない）。"""
    import subprocess

    def git(*a):
        return subprocess.run(["git", *a], cwd=ROOT, check=True, timeout=120, capture_output=True, text=True)
    try:
        git("add", "-A", "post-queue", "announce/history.jsonl")
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode:
            git("commit", "-q", "-m", "予約・アップ係 投稿記録")
        git("pull", "-q", "--rebase", "origin", "main")
    except Exception as e:  # noqa: BLE001
        subprocess.run(["git", "rebase", "--abort"], cwd=ROOT, capture_output=True)
        print(f"最新の予約に合わせられなかった（{type(e).__name__}）")
        return None
    return load_items()


def x_balance(it, e, t):
    """Xの利用残高切れ。買い足しは鈴木さんの判断（こちらでは何も買わない）。"""
    if it["platform"] == "x" and re.search(r"(error|HTTP|status)\D{0,3}402|402 Payment|credits? (are )?depleted", str(e), re.I):
        alert("x_balance", f"402_{t:%Y-%m-%d}", "Xの利用残高が切れました（402）。買い足しは鈴木さんの判断です。本人Xの投稿は止まっています", t)


def process(items, dry, used, failed_media):
    t = now()
    failed = 0
    led = None
    for path, it in items:
        # 出し終わったものは、NG・動画なし・6時間超を知らせる前に done へ移す（投稿で動画が消えたあとの誤報を防ぐ）
        try:
            due = parse_at(it["at"]) <= t
        except Exception:  # noqa: BLE001
            due = False
        if due and not dry and os.environ.get("DROPBOX_REFRESH_TOKEN"):
            if led is None:
                try:
                    led = media_mod().read_ledger(LEDGER)
                except Exception:  # noqa: BLE001
                    led = {}  # 読めないときは下の確認（出す直前）で止まる
            name = os.path.basename(path)
            if led.get(name, {}).get("state") == "posted":
                print(f"済み扱い {name}: 台帳に posted の記録がある")
                it["result"] = ledger_result(led[name])
                save(path, it); shutil.move(path, os.path.join(DONE, name))
                continue
        bad = rules.check(it)
        if bad:  # 決まりに合わないものは出さない。時刻が来たら赤くして、理由つきで知らせる
            try:
                at_ng = parse_at(it["at"])
                if at_ng <= t:
                    nm = os.path.basename(path)
                    alert(nm, "ng", "決まりに合わないので出していません：" + " / ".join(bad)[:300], t)
                    if t - at_ng > LATE_LIMIT and not dry:  # 6時間たったNGは done に移す（赤が続いて本当の失敗が埋もれないように）
                        it["result"] = {"status": "ng", "reasons": bad, "checked_at": t.isoformat(timespec="minutes")}
                        save(path, it); shutil.move(path, os.path.join(DONE, nm))
                    else:
                        failed += 1
            except Exception:  # noqa: BLE001  時刻が読めない：すぐ知らせる
                nm = os.path.basename(path)
                if not dry and alert(nm, "ng", "決まりに合わないので出しません：" + " / ".join(bad)[:300], t):
                    failed += 1
            continue
        at = parse_at(it["at"])
        if at > t:
            # 前もっての点検：3時間以内に出す予定なのに動画・画像がDropboxにまだ無ければ、時刻の前にPへ知らせる（1件1回）
            if not dry and it.get("media") and at - t <= dt.timedelta(hours=3) and "://" not in it["media"]:
                try:
                    present = media_mod().exists(it["media"])
                except Exception:  # noqa: BLE001
                    present = True  # 確かめられないときは知らせない
                if not present:
                    alert(os.path.basename(path), "pre", f"{it['at']} に出す予定なのに、動画・画像がまだDropboxにありません（{it['media']}）", t)
            continue
        name = os.path.basename(path)
        if t - at > LATE_LIMIT:
            print(f"見送り {name}: 予定 {it['at']} から6時間以上たったので自動では出しません")
            if dry:
                continue
            alert(name, "skipped", f"{it['at']} の予定から6時間以上たったので出していません", t)
            it["result"] = {"status": "skipped_late", "checked_at": t.isoformat(timespec="minutes")}
            save(path, it); shutil.move(path, os.path.join(DONE, name))
            continue
        if dry:
            print(f"[dry-run] 出す予定: {name}"); continue
        miss = missing_keys(it)
        if miss:  # 鍵がまだないSNSは、置いたまま待つ（消さない・出さない）
            print(f"待機 {name}: 鍵が未登録 {miss}")
            alert(name, "nokey", f"出す時刻ですが、鍵が未登録なので出していません（{'、'.join(miss)}）", t)
            continue
        twin = same_as(name, it, t)
        if twin:  # 二重に置かれた：出さずに知らせる（6時間たったら見送りになる）
            print(f"待機 {name}: 同じものを {twin} で出している。わざと出すなら again: true")
            alert(name, "twin", f"同じものを {twin} で出している（または出たかもしれない）ので出していません。わざと出すときは again を付けて置き直してください", t)
            continue
        if it.get("media"):  # 動画・画像がまだDropboxに上がりきっていなければ、出さずに待つ（6時間過ぎたら上で見送り）
            try:
                ready = media_mod().exists(it["media"])
            except Exception as e:  # noqa: BLE001
                print(f"待機 {name}: Dropboxを確かめられない（{type(e).__name__}）。次の回にもう一度見る")
                if t - parse_at(it["at"]) > dt.timedelta(minutes=30):
                    failed += 1
                    alert(name, "check", f"予定の時刻から30分たってもDropboxを確かめられません（{type(e).__name__}）。出ていません", t)
                continue
            if not ready:
                print(f"待機 {name}: 動画・画像がまだDropboxにない（{it['media']}）。次の回にもう一度見る")
                if t - parse_at(it["at"]) > dt.timedelta(minutes=30):  # 置き場所の書き間違いなどに気づけるよう赤くする
                    print(f"  ⚠ {name}: 予定の時刻から30分たっても動画・画像がない")
                    failed += 1
                    alert(name, "late", f"予定の時刻から30分たっても動画・画像がDropboxにない（{it['media']}）。出ていません", t)
                continue
        # 二重投稿の防止：出す前に Dropbox の台帳に「出し始めた」と書く。台帳にあれば出さない
        #（記録の保存に失敗して同じ予約がもう一度残っても、二度は出ない）
        try:
            ledger = media_mod().read_ledger(LEDGER)
        except Exception as e:  # noqa: BLE001
            print(f"待機 {name}: 二重投稿防止の台帳を読めない（{type(e).__name__}）。次の回にもう一度見る")
            if t - at > dt.timedelta(minutes=30):
                failed += 1
                alert(name, "ledger", f"予定の時刻から30分たっても二重投稿防止の記録を読めません（{type(e).__name__}）。出ていません", t)
            continue
        tries = 0
        if ledger.get(name, {}).get("state") == "retry":  # 前の回は送信の前で失敗した
            tries = ledger[name].get("n", 1)
            if t - parse_at(ledger[name]["at"]) < RETRY_GAP:  # 5分ごとの読み直しで、やり直しの回数を使い切らない
                continue
        elif name in ledger:
            st = ledger[name].get("state")
            print(f"済み扱い {name}: 台帳に {st} の記録がある。もう一度は出さない")
            it["result"] = ledger_result(ledger[name])
            if st == "failed":
                failed += 1
                alert(name, "samename", "前に出せなかったのと同じ名前なので出していません。別の名前で置いてください", t)
            elif st != "posted":  # 出し始めたまま止まった：出たかどうか分からないので人が確かめる
                print(f"  ⚠ {name} は途中で止まった記録。SNSで出たか確かめ、出し直すなら別のファイル名で置く")
                failed += 1
                alert(name, "stuck", "投稿の途中で止まりました。SNSで出たか確かめてください（自動では出し直しません）", t)
            save(path, it); shutil.move(path, os.path.join(DONE, name))
            continue
        cut = (t - dt.timedelta(days=60)).isoformat()
        ledger = {k: v for k, v in ledger.items() if v.get("at", "9") >= cut[:10]}  # 60日より古い記録は落とす
        ledger[name] = {"state": "posting", "at": t.isoformat(timespec="minutes")}
        try:
            media_mod().write_json(LEDGER, ledger)
        except Exception as e:  # noqa: BLE001
            print(f"待機 {name}: 台帳に書けない（{type(e).__name__}）。次の回にもう一度見る")
            if t - at > dt.timedelta(minutes=10):  # Dropboxがいっぱいなど。黙って止まらないように
                failed += 1
                alert(name, "write", f"Dropboxに記録を書けないので出していません（{type(e).__name__}）。空き容量を確かめてください", t)
            continue
        print(f"投稿 {name} ...", flush=True)
        try:
            res = adapter(it["platform"])(it)
        except NotSent as e:  # 送信の前の失敗：台帳の印を外し、予約を残して次の回にやり直す
            traceback.print_exc()
            failed_media.add(it.get("media"))
            if tries < RETRY_MAX:
                ledger[name] = {"state": "retry", "n": tries + 1, "at": t.isoformat(timespec="minutes")}
                try:
                    media_mod().write_json(LEDGER, ledger)
                    print(f"  投稿の前で失敗。次の回にやり直します（{tries + 1}回目の失敗）")
                    continue
                except Exception:  # noqa: BLE001  印を外せない：やり直さず下で知らせる
                    pass
            failed += 1
            it["result"] = {"status": "error", "sent": "no", "error": str(e)[:500], "at": t.isoformat(timespec="minutes")}
            mark_failed(ledger, name, t)
            alert(name, "error", "出せませんでした（投稿の前で失敗。出ていません）。自動のやり直しは終わりです。直すときは別の名前で置いてください", t)
            x_balance(it, e, t)
            save(path, it); shutil.move(path, os.path.join(DONE, name))
            continue
        except (Exception, SystemExit) as e:  # 失敗しても自動で再送しない（重複投稿を防ぐ）。人が見て直す
            traceback.print_exc()
            failed += 1
            failed_media.add(it.get("media"))
            refused = isinstance(e, Rejected)
            it["result"] = {"status": "error", "sent": "no" if refused else "unknown", "error": str(e)[:500], "at": t.isoformat(timespec="minutes")}
            if refused:
                mark_failed(ledger, name, t)
                alert(name, "error", "出せませんでした（SNSに断られました。出ていません）。自動では出し直しません。直すときは別の名前で置いてください", t)  # 鍵や本文は書かない
            else:
                alert(name, "error", f"出たかもしれません（{type(e).__name__}）。SNSで確かめてから直してください。自動では出し直しません", t)
            x_balance(it, e, t)
            save(path, it); shutil.move(path, os.path.join(DONE, name))
            continue
        it["result"] = dict(res, status="posted", posted_at=now().isoformat(timespec="minutes"))
        try:
            ledger[name] = {"state": "posted", "at": it["result"]["posted_at"], "id": res.get("id")}
            media_mod().write_json(LEDGER, ledger)
        except Exception:  # noqa: BLE001
            pass  # 「出し始めた」の記録は残っているので、二度は出ない
        save(path, it); shutil.move(path, os.path.join(DONE, name))
        print(f"  済み: {res.get('url') or res.get('id')}")
        if res.get("reply_error"):
            failed += 1
            alert(name, "reply", f"本体は出ましたが、返信（リンク）だけ出ていないかもしれません。本体: {res.get('url') or res.get('id')}。返信を確かめてください（本体は出し直さない）", t)
            x_balance(it, res["reply_error"], t)
        if tries:  # やり直して出た：使い終わった動画として消してよい
            failed_media.discard(it.get("media"))
        if it.get("media") and not it.get("keep"):
            used.add(it["media"])
    return failed


def mark_failed(ledger, name, t):
    """出ていないと分かる失敗を台帳に残す（書けなくても「出し始めた」が残るので二重にはならない）。"""
    ledger[name] = {"state": "failed", "at": t.isoformat(timespec="minutes")}
    try:
        media_mod().write_json(LEDGER, ledger)
    except Exception:  # noqa: BLE001
        pass


def cleanup(used, failed_media):
    """Dropboxの容量を空けるため、使い終わった動画・画像を消す。
    同じファイルを使う予約がまだ残っているとき・失敗したとき・keep: true のときは消さない。"""
    if not used:
        return
    pending = {it.get("media") for _, it in load_items()}
    if BROKEN:  # 読めない予約がどのファイルを使うか分からないので、今回は消さない
        return
    for m in sorted(used - pending - failed_media):
        try:
            if media_mod().delete_after_use(m):
                print(f"Dropboxから消しました（容量の確保）: {m}")
        except Exception as e:
            print(f"消せませんでした（あとで手で消してください）: {m} {e}")


def media_mod():
    import media
    return media


if __name__ == "__main__":
    main()
