#!/usr/bin/env python3
"""投稿文係：ライブ切り抜きの投稿文を、鈴木さんOK済みの型どおりに作る（Claude を使わない）。
  インスタ（英語だけ）:  [Live Archive] 見出し ＋ UPCOMING SHOWS（これからのリーダーライブ）＋ ハッシュタグ
  日本語の「ライブ情報」: YouTube・TikTok・Facebook の説明に付ける、これからのリーダーライブの一覧
  ショートの題名:        【ライブ映像アーカイブ】バンド名 日付 会場

  python3 tools/announce/captions.py --day 2026-12-16 --head-en "Hironori Suzuki Electric BeBoplicity Band (EBBB) – 2025.1.7"
  python3 tools/announce/captions.py --day 2026-12-16 --title "鈴木宏紀 Electric BeBoplicity Band (EBBB) 2025.1.7"
  python3 tools/announce/captions.py --blocks     announce/blocks/ に今日の版を書き出す（毎朝の自動更新）
終わったライブは自動で消え、announce/gigs.json に足したライブは自動で入る。"""
import argparse, datetime as dt, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "post"))
import rules  # noqa: E402

JST = dt.timezone(dt.timedelta(hours=9))
WD_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
WD_JA = "月火水木金土日"


DATES = re.compile(r"\d{1,2}/\d{1,2}(?:\s*[・&]\s*\d{1,2}/\d{1,2})*")


def load():
    d = json.load(open(os.path.join(ROOT, "announce", "gigs.json"), encoding="utf-8"))
    for g in d["gigs"]:
        g["_d"] = dt.date.fromisoformat(g["date"])
    return d


def upcoming(d, day):
    return sorted([g for g in d["gigs"] if g.get("leader") and g.get("announce", True) and g.get("en") and g["_d"] >= day],
                  key=lambda g: g["_d"])


def ebbb_dates(gs, sep):
    return sep.join(f"{g['_d'].month}/{g['_d'].day}" for g in gs if "EBBB" in g["name"])


def drop_past(footer, dates):
    """EBBBのまとめの文から、終わった日付と、その日だけに出る人の名前を落とす。元の文は gigs.json のまま。
    dates はこれから出す EBBB のライブの日付（"1/26" の形）。"""
    if all(x in dates for x in re.findall(r"\d{1,2}/\d{1,2}", footer)):
        return footer  # 終わった日付がない間は、行の形によらず元のまま出す（文づくりを止めない）
    head, body = footer.split("\n", 1)
    one = r"[^()/\n]+\([^()\n]*\)\s*(?:/\s*)?"
    m = re.fullmatch(f"((?:{one})+)(.*)", body)
    if not m:
        sys.exit("EBBB のメンバーの行が読めない。gigs.json の footer を確かめる")
    keep, changed = [], False
    for w in re.findall(one, m[1]):
        found = DATES.search(w, w.index("("))
        if not found:
            keep.append(w)
            continue
        old = re.findall(r"\d{1,2}/\d{1,2}", found[0])
        left = [x for x in old if x in dates]
        changed |= left != old
        if left:
            sep = " & " if "&" in found[0] else "・"
            keep.append(w if left == old else w[:found.start()] + sep.join(left) + w[found.end():])
    if not changed:
        return footer
    names = "".join(keep).rstrip(" /")
    return head + "\n" + names + (" " if m[2] else "") + m[2].lstrip(" /")


def block_en(d, day):
    gs = upcoming(d, day)
    out = []
    for g in gs:
        e = g["en"]
        if not e.get("venue"):
            print(f"⚠ {g['date']} のライブは英語の会場がないので飛ばした", file=sys.stderr)
            continue
        head = f"{g['_d'].month}/{g['_d'].day} ({WD_EN[g['_d'].weekday()]})" + (f" {e['when']}" if e.get("when") else "")
        lines = [head, e["venue"]] + [x for x in (e.get("name"), e.get("members"), e.get("times"), e.get("price")) if x]
        out.append("\n".join(lines))
    if ebbb_dates(gs, ", "):
        out.append(drop_past(d["footer"]["ebbb_en"], ebbb_dates(gs, ",").split(",")).format(dates=ebbb_dates(gs, ", ")))
    return "\n\n".join(out)


def block_ja(d, day):
    gs = upcoming(d, day)
    out = ["鈴木宏紀　ライブ情報"]
    for g in gs:
        i = g.get("info") or {}
        if not i.get("venue"):
            print(f"⚠ {g['date']} のライブは日本語の情報（info）がないので飛ばした", file=sys.stderr)
            continue
        lines = [f"{g['_d'].month}/{g['_d'].day}({WD_JA[g['_d'].weekday()]}) {i['venue']}"] + [x for x in (i.get("name"), i.get("members"), i.get("line")) if x]
        out.append("\n".join(lines))
    if ebbb_dates(gs, "・"):
        out.append(drop_past(d["footer"]["ebbb_ja"], ebbb_dates(gs, ",").split(",")).format(dates=ebbb_dates(gs, "・")))
    out.append(d["footer"]["ja_end"])
    return "\n\n".join(out)


def instagram(d, day, head_en):
    cap = f"[Live Archive] {head_en}\n\nUPCOMING SHOWS (leader gigs)\n\n{block_en(d, day)}\n\n{d['footer']['en_tags']}"
    return cap


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--day")
    a.add_argument("--head-en", help="インスタの見出し（[Live Archive] のあと）例: artifact – 2024.7.21 Kurashiki")
    a.add_argument("--title", help="ショート題名の中身 例: 寺久保エレナカルテット 2023.9.22 銀座")
    a.add_argument("--ja", action="store_true", help="日本語のライブ情報だけ出す")
    a.add_argument("--blocks", action="store_true")
    a.add_argument("--out")
    o = a.parse_args()
    day = dt.date.fromisoformat(o.day) if o.day else dt.datetime.now(JST).date()
    d = load()
    if o.blocks:
        bd = os.path.join(ROOT, "announce", "blocks")
        os.makedirs(bd, exist_ok=True)
        open(os.path.join(bd, "upcoming_en.txt"), "w", encoding="utf-8").write(block_en(d, day) + "\n")
        open(os.path.join(bd, "live_info_ja.txt"), "w", encoding="utf-8").write(block_ja(d, day) + "\n")
        print(f"{day} の版を announce/blocks/ に書いた")
        return
    res = []
    if o.head_en:
        cap = instagram(d, day, o.head_en)
        errs = rules.check({"platform": "instagram", "kind": "reel", "at": f"{day.isoformat()}T12:00", "ok": "x", "media": "x", "caption": cap})
        if errs:
            sys.exit("インスタの点検で止めた: " + " / ".join(errs))
        res.append(cap)
    if o.title:
        t = f"【ライブ映像アーカイブ】{o.title}"
        errs = [e for e in rules.check({"platform": "x", "kind": "text", "at": f"{day.isoformat()}T12:00", "ok": "x", "text": t}) if "表記" in e or "EBBB" in e]
        if errs:
            sys.exit("題名の点検で止めた: " + " / ".join(errs))
        res.append(t)
    if o.ja or not res:
        res.append(block_ja(d, day))
    text = "\n\n".join(res)
    if o.out:
        open(o.out, "w", encoding="utf-8").write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
