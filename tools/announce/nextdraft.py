#!/usr/bin/env python3
"""次の投稿の下書き（試作）：動画の情報から、題名・文面・次の空き日時を作って表示する。予約には入れない・送らない。
鈴木さんのOKが要る。文の型は決まりと、これまで出した投稿に合わせる（連絡先は過去の投稿から写すので、コードに書かない）。
  python3 tools/announce/nextdraft.py lesson --word1 チューニング --word2 "ネジ1個だけ回してない？" --start 2027-01-04
  python3 tools/announce/nextdraft.py live --band "artifact" --date 2024.11.24 --venue "No Room For Squares" --en "artifact – 2024.11.24 No Room For Squares, Tokyo" --start 2027-01-04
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


def next_day(platform, kind, start, hhmm):
    """start 以降で、その時刻にまだ予約がない最初の日。"""
    used = {str(i.get("at", ""))[:16] for i in queued() if i.get("platform") == platform and i.get("kind") == kind}
    d = start
    while f"{d}T{hhmm}" in used:
        d += dt.timedelta(days=1)
    return f"{d}T{hhmm}"


def lesson_footer():
    """直近に出したFBのレッスン投稿にある「レッスン受付中」の行（募集と連絡先）。"""
    for p in sorted(glob.glob(os.path.join(ROOT, "post-queue", "done", "*_facebook_*.json")), reverse=True):
        t = json.load(open(p, encoding="utf-8")).get("text", "")
        if t.startswith("【ドラム】") and "レッスン受付中" in t:
            return next(l for l in t.split("\n") if "レッスン受付中" in l)
    return ""


def build(a):
    d = captions.load()
    start = dt.date.fromisoformat(a.start)
    if a.kind == "lesson":
        yt = f"【ドラム】{a.word1} {a.word2} #ドラム #ドラムレッスン #drums"
        post = f"【ドラム】{a.word1} {a.word2}\n\n{lesson_footer()}".strip()
        out = {"youtube": {"title": yt}, "facebook": {"at": next_day("facebook", "video", start, "19:00"), "text": post},
               "threads": {"text": post}}
    else:
        title = f"【ライブ映像アーカイブ】{a.band} {a.date} {a.venue}".strip()
        out = {"youtube": {"title": f"{title} #jazz #ジャズドラム #drums"},
               "facebook": {"at": next_day("facebook", "video", start, "12:00"), "text": title},
               "threads": {"text": title}}
        if a.en:
            day = next_day("instagram", "reel", start, "12:00")
            out["instagram"] = {"at": day, "caption": captions.instagram(d, dt.date.fromisoformat(day[:10]), a.en)}
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=["lesson", "live"])
    for n in ("word1", "word2", "band", "date", "venue", "en"):
        p.add_argument("--" + n, default="")
    p.add_argument("--start", required=True)
    out = build(p.parse_args())
    ng = []
    for k, v in out.items():
        t = v.get("text") or v.get("caption") or v.get("title", "")
        ng += [f"{k}: {m}" for rx, m in rules.WRONG_NAMES if rx.search(t)]
    print(json.dumps(out, ensure_ascii=False, indent=1))
    print("名前の点検:", ng or "問題なし")


if __name__ == "__main__":
    main()
