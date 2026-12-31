#!/usr/bin/env python3
"""次の投稿の下書き（試作）：動画の情報から、題名・文面・次の空き日時を作る。予約には入れない・送らない。
出力は動画編集アプリの確認待ちが読む「<名前>_投稿.json」の形（[{platform, kind, at, caption/text}, ...]）。
鈴木さんが画面で直してOKを押したものだけが予約に進む（このプログラムは予約に触れない）。
  python3 tools/announce/nextdraft.py lesson --word1 チューニング --word2 "ネジ1個だけ回してない？" --start 2027-01-04
  python3 tools/announce/nextdraft.py live --band artifact --date 2024.11.24 --venue "No Room For Squares" \
      --en "artifact – 2024.11.24 No Room For Squares, Tokyo" --start 2027-01-04
  どちらにも --fb-plan 予定表.json --yt-plan YouTube予約.json --pending 確認待ち が要る。--jazz（ジャズの話） --out 出力先
"""
import argparse, datetime as dt, glob, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import captions  # noqa: E402
import rules  # noqa: E402  (captions が tools/post を通す)

ROOT = captions.ROOT


def queued():
    out = []
    for sub in ("items", "done"):
        for p in glob.glob(os.path.join(ROOT, "post-queue", sub, "*.json")):
            try:
                out.append(json.load(open(p, encoding="utf-8")))
            except (OSError, ValueError):
                pass
    return out


def jst_slot(t):
    """YouTubeの予約の1行（{"at": …} か日時の文字）→日本時間の "YYYY-MM-DDTHH:MM"。読めなければ止まる。"""
    v = (t.get("at") or t.get("publishAt")) if isinstance(t, dict) else t
    try:
        at = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"YouTubeの予約に読めない行があるので作らない：{str(t)[:60]}")
    if at.tzinfo:
        at = at.astimezone(captions.JST)
    return at.strftime("%Y-%m-%dT%H:%M")


def used_slots(plan, pending, yt_plan):
    """使っている日時 {SNS: {"YYYY-MM-DDTHH:MM"}}：予約・出した記録・FB予定表・YouTubeの予約・OK待ちの下書き。"""
    used = {k: set() for k in ("facebook", "instagram", "youtube")}
    if not os.path.isdir(pending):
        raise ValueError("確認待ちのフォルダが見つからないので作らない")
    rows = queued()
    for f in glob.glob(os.path.join(pending, "*_投稿.json")):
        with open(f, encoding="utf-8") as h:
            rows += json.load(h)  # 読めなければ止まる（空きと間違えない）
    for x in rows:
        k = x.get("platform")
        if k in used and x.get("kind") != "story" and not (k == "instagram" and x.get("kind") != "reel"):
            used[k].add(str(x.get("at", ""))[:16])
    used["facebook"] |= {f"{e.get('date')}T{e.get('time')}" for e in plan}
    used["youtube"] |= {jst_slot(t) for t in yt_plan}
    return used


def free_day(used, start, hhmm, platforms):
    """全部のSNSでその時刻が空いている最初の日（同じ素材は同じ日）。"""
    d = start
    while any(f"{d}T{hhmm}" in used[k] for k in platforms):
        d += dt.timedelta(days=1)
    return f"{d}T{hhmm}"


def lesson_footer():
    """直近に出したFBのレッスン投稿にある「レッスン受付中」の行（募集と連絡先。コードに連絡先を書かない）。"""
    for p in sorted(glob.glob(os.path.join(ROOT, "post-queue", "done", "*_facebook_*.json")), reverse=True):
        t = json.load(open(p, encoding="utf-8")).get("text", "")
        if t.startswith("【") and "レッスン受付中" in t:
            return next(l for l in t.split("\n") if "レッスン受付中" in l)
    return ""


def live_footer(d, day, n=2):
    """ライブ動画の文に入れる告知（これからのリーダーライブを近い順に n 件）。日本語の情報がないライブは飛ばす。"""
    out = []
    for g in captions.upcoming(d, day):
        i = g.get("info") or {}
        if i.get("venue") and i.get("line"):
            head = f"{g['_d'].month}/{g['_d'].day}({captions.WD_JA[g['_d'].weekday()]}) {i['venue']}"
            out.append("\n".join([head] + [x for x in (i.get("name"), i.get("members"), i.get("line")) if x]))
    if not out:
        raise ValueError("告知に入れるライブの情報がないので作らない")
    return "今後のリーダーライブ\n\n" + "\n\n".join(out[:n])


def build(a, plan, yt_plan, pending, today=None):
    today = today or dt.datetime.now(captions.JST).date()
    need = ["word1", "word2"] if a.kind == "lesson" else ["band", "date", "venue", "en"]
    miss = [n for n in need if not getattr(a, n).strip()]
    if miss:
        raise ValueError("足りないので作らない：" + "、".join(miss))
    if not isinstance(plan, list) or not isinstance(yt_plan, list):
        raise ValueError("FB予定表とYouTubeの予約は一覧の形で渡す")
    start = dt.date.fromisoformat(a.start)
    if start <= today:
        raise ValueError("--start は明日より後にする")
    d = captions.load()
    used = used_slots(plan, pending, yt_plan)
    if a.kind == "lesson":
        head = "【ジャズドラム】" if a.jazz else "【ドラム】"
        title = f"{head}{a.word1} {a.word2}"
        footer = lesson_footer()
        if not footer:
            raise ValueError("募集の行が過去の投稿に見つからないので作らない")
        post = f"{title}\n\n{footer}"
        tagged = f"{title} #ドラム #ドラムレッスン #drums"
        at = free_day(used, start, "19:00", ("facebook", "youtube"))
    else:
        title = f"【ライブ映像アーカイブ】{a.band} {a.date} {a.venue}"
        tagged = f"{title} #jazz #ジャズドラム #drums"
        at = free_day(used, start, "12:00", ("facebook", "youtube", "instagram"))
        post = f"{title}\n\n{live_footer(d, dt.date.fromisoformat(at[:10]))}"
    drafts = [{"platform": "youtube", "kind": "short", "at": at, "title": tagged},
              {"platform": "facebook", "kind": "video", "at": at, "text": post},
              {"platform": "threads", "kind": "video", "at": at, "text": post},
              {"platform": "tiktok", "kind": "video", "at": at, "caption": tagged}]
    if a.kind == "live":
        drafts.append({"platform": "instagram", "kind": "reel", "at": at,
                       "caption": captions.instagram(d, dt.date.fromisoformat(at[:10]), a.en)})
    return drafts  # 本人Xは作らない：昼の動画（x-queue）と二重になるので、道を1つに決めてから


def check(drafts):
    """予約・アップ係と同じ決まりの点検（OKと動画はまだ無いので仮のものを足して見る）。"""
    ng = []
    for x in drafts:
        t = x.get("text") or x.get("caption") or x.get("title", "")
        if x["platform"] in ("youtube", "tiktok"):  # FBの投稿と同じ点検に通す
            y = {"platform": "facebook", "kind": "video", "at": x["at"], "ok": "下書き", "media": "/sns_queue/draft.mp4", "text": t}
            ng += [f"{x['platform']}: {m}" for m in rules.check(y)]
        else:
            ng += [f"{x['platform']}: {m}" for m in rules.check(dict(x, ok="下書き", media="/sns_queue/draft.mp4"))]
    return ng


def main():
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=["lesson", "live"])
    for n in ("word1", "word2", "band", "date", "venue", "en", "out"):
        p.add_argument("--" + n, default="")
    p.add_argument("--jazz", action="store_true")
    p.add_argument("--start", required=True)
    p.add_argument("--fb-plan", required=True, help="Dropboxの /post-bot/fb_plan.json")
    p.add_argument("--yt-plan", required=True, help="YouTubeの予約済み日時の一覧（JSON）")
    p.add_argument("--pending", required=True, help="確認待ちのフォルダ")
    a = p.parse_args()

    def read(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    if a.out and os.path.exists(a.out):
        sys.exit(f"{a.out} はもうあります（直した文を上書きしない）")
    try:
        drafts = build(a, read(a.fb_plan), read(a.yt_plan), a.pending)
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    text = json.dumps(drafts, ensure_ascii=False, indent=1)
    ng = check(drafts)
    if ng:
        print(text)
        sys.exit("決まりの点検に合わないので置かない: " + " / ".join(ng))
    if a.out:
        with open(a.out, "x", encoding="utf-8") as f:
            f.write(text + "\n")
    else:
        print(text)


if __name__ == "__main__":
    main()
