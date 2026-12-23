#!/usr/bin/env python3
"""次の投稿の下書き（試作）：動画の情報から、題名・文面・次の空き日時を作る。予約には入れない・送らない。
出力は動画編集アプリの確認待ちが読む「<名前>_投稿.json」の形（[{platform, kind, at, caption/text}, ...]）。
鈴木さんが画面で直してOKを押したものだけが予約に進む（このプログラムは予約に触れない）。
  python3 tools/announce/nextdraft.py lesson --word1 チューニング --word2 "ネジ1個だけ回してない？" --start 2027-01-04
  python3 tools/announce/nextdraft.py live --band artifact --date 2024.11.24 --venue "No Room For Squares" \
      --en "artifact – 2024.11.24 No Room For Squares, Tokyo" --song "♪Dear Crocodiles - 速水真理" --start 2027-01-04
  --jazz（レッスンがジャズの話のとき） --fb-plan 予定表.json（Dropboxのfb_plan.json） --out 出力先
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


def next_day(platform, kind, start, hhmm, plan=()):
    """start 以降で、その時刻にまだ予約（FBは予定表も）がない最初の日。"""
    used = {str(i.get("at", ""))[:16] for i in queued() if i.get("platform") == platform and i.get("kind") == kind}
    if platform == "facebook":
        used |= {f"{e.get('date')}T{e.get('time')}" for e in plan}
    d = start
    while f"{d}T{hhmm}" in used:
        d += dt.timedelta(days=1)
    return f"{d}T{hhmm}"


def lesson_footer():
    """直近に出したFBのレッスン投稿にある「レッスン受付中」の行（募集と連絡先。コードに連絡先を書かない）。"""
    for p in sorted(glob.glob(os.path.join(ROOT, "post-queue", "done", "*_facebook_*.json")), reverse=True):
        t = json.load(open(p, encoding="utf-8")).get("text", "")
        if t.startswith("【") and "レッスン受付中" in t:
            return next(l for l in t.split("\n") if "レッスン受付中" in l)
    return ""


def next_gig(d, day):
    """day より後の、次のリーダーライブ（日本語の情報があるもの）。"""
    return next((g for g in captions.upcoming(d, day + dt.timedelta(days=1)) if (g.get("info") or {}).get("venue")), None)


def x_text(d, day, song):
    g = next_gig(d, day)
    lines = []
    if g:
        i = g["info"]
        lines += [f"{g['_d'].month}/{g['_d'].day}（{captions.WD_JA[g['_d'].weekday()]}）{i['venue']}", i.get("name", ""), i.get("line", ""), ""]
    if song:
        lines += [song, ""]
    lines.append("#ジャズ")
    return "\n".join(l for i, l in enumerate(lines) if l or (i and lines[i - 1]))


def build(a, plan=()):
    d = captions.load()
    start = dt.date.fromisoformat(a.start)
    drafts = []
    if a.kind == "lesson":
        head = "【ジャズドラム】" if a.jazz else "【ドラム】"
        title = f"{head}{a.word1} {a.word2}"
        post = f"{title}\n\n{lesson_footer()}".strip()
        at = next_day("facebook", "video", start, "19:00", plan)
        drafts += [{"platform": "youtube", "kind": "short", "at": at, "title": f"{title} #ドラム #ドラムレッスン #drums"},
                   {"platform": "facebook", "kind": "video", "at": at, "text": post},
                   {"platform": "threads", "kind": "video", "at": at, "text": post},
                   {"platform": "tiktok", "kind": "video", "at": at, "caption": f"{title} #ドラム #ドラムレッスン #drums"}]
    else:
        title = f"【ライブ映像アーカイブ】{a.band} {a.date} {a.venue}".strip()
        at = next_day("facebook", "video", start, "12:00", plan)
        day = dt.date.fromisoformat(at[:10])
        tagged = f"{title} #jazz #ジャズドラム #drums"
        drafts += [{"platform": "youtube", "kind": "short", "at": at, "title": tagged},
                   {"platform": "facebook", "kind": "video", "at": at, "text": title},
                   {"platform": "threads", "kind": "video", "at": at, "text": title},
                   {"platform": "tiktok", "kind": "video", "at": at, "caption": tagged},
                   {"platform": "x", "kind": "video", "at": f"{day}T12:12", "text": x_text(d, day, a.song)}]
        if a.en:
            iat = next_day("instagram", "reel", day, "12:00")
            drafts.append({"platform": "instagram", "kind": "reel", "at": iat,
                           "caption": captions.instagram(d, dt.date.fromisoformat(iat[:10]), a.en)})
    return drafts


def check(drafts):
    """予約・アップ係と同じ決まりの点検（OKと動画はまだ無いので仮のものを足して見る）。"""
    ng = []
    for x in drafts:
        t = x.get("text") or x.get("caption") or x.get("title", "")
        if x["platform"] in ("youtube", "tiktok"):
            ng += [f"{x['platform']}: {m}" for rx, m in rules.WRONG_NAMES if rx.search(t)]
        else:
            ng += [f"{x['platform']}: {m}" for m in rules.check(dict(x, ok="下書き", media="/sns_queue/draft.mp4"))]
    return ng


def main():
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=["lesson", "live"])
    for n in ("word1", "word2", "band", "date", "venue", "en", "song", "out", "fb-plan"):
        p.add_argument("--" + n, default="")
    p.add_argument("--jazz", action="store_true")
    p.add_argument("--start", required=True)
    a = p.parse_args()
    plan = json.load(open(a.fb_plan, encoding="utf-8")) if a.fb_plan else []
    drafts = build(a, plan)
    text = json.dumps(drafts, ensure_ascii=False, indent=1)
    if a.out:
        if os.path.exists(a.out):
            sys.exit(f"{a.out} はもうあります（直した文を上書きしない）")
        open(a.out, "w", encoding="utf-8").write(text + "\n")
    else:
        print(text)
    print("決まりの点検:", check(drafts) or "問題なし", file=sys.stderr)
    if not a.fb_plan:
        print("⚠ FB予定表を渡していないので、FBの空きは予約と出した記録だけで見ています", file=sys.stderr)


if __name__ == "__main__":
    main()
