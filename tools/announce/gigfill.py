#!/usr/bin/env python3
"""お店の公式ページから、告知に足りない時刻・料金を announce/gigs.json に埋める（Claude を使わない）。
対象は国分寺M's・六本木Alfie・新宿PIT INN。空いている項目だけ埋め、書いてあるものは変えない。
その日の行に「鈴木宏紀」の名前がないとき、書き方がいつもと違うときは、推測せずに何もしない（理由は表示する）。
ドリンクのことは書かない決まり。PIT INN だけ「(1DRINK付)」を付ける。

  python3 tools/announce/gigfill.py             埋めて保存
  python3 tools/announce/gigfill.py --dry-run   表示だけ（保存しない）
"""
import argparse, datetime as dt, html, json, os, re, unicodedata, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GIGS = os.path.join(ROOT, "announce", "gigs.json")
JST = dt.timezone(dt.timedelta(hours=9))
HORIZON = 92
ME = "鈴木宏紀"
T = r"(\d{1,2}:\d{2})"
WD = "月火水木金土日"
WD_EN = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def to_lines(page):
    """HTML を行の並びにする。全角の数字・記号は半角にそろえる。"""
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>|<!--.*?-->", "", page)
    page = re.sub(r"[\r\n\t]+", " ", page)
    page = re.sub(r"(?i)<br\s*/?>|</?(p|div|tr|li|h\d|dt|dd|dl|table|section|article|ul)\b[^>]*>", "\n", page)
    page = unicodedata.normalize("NFKC", html.unescape(re.sub(r"<[^>]+>", " ", page))).replace("\\", "¥")
    return [x for x in (re.sub(r"\s+", " ", l).strip() for l in page.split("\n")) if x]


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=30).read()
    m = re.search(rb"charset=[\"']?([\w-]+)", raw[:3000], re.I)
    for enc in ([m.group(1).decode()] if m else []) + ["utf-8", "cp932", "euc-jp"]:
        try:
            return to_lines(raw.decode(enc))
        except (UnicodeDecodeError, LookupError):
            continue
    return to_lines(raw.decode("utf-8", "replace"))


def yen(s):
    return f"¥{int(s.replace(',', '')):,}"


def day_block(lines, start, any_day):
    """その日の見出しの行から、次の日の見出しの手前まで。同じ日の見出しが1つだけのときに返す。"""
    at = [i for i, l in enumerate(lines) if re.match(start, l, re.I)]
    if len(at) != 1:
        return None
    end = next((i for i in range(at[0] + 1, len(lines)) if re.match(any_day, lines[i], re.I)), len(lines))
    return lines[at[0]:end]


def parse_ms(lines, d):
    b = day_block(lines, rf"{d.day}\({WD[d.weekday()]}\)", rf"\d{{1,2}}\([{WD}]\)|open ")
    if not b or ME not in " ".join(b).replace(" ", ""):
        return None
    row, page = " ".join(b), " ".join(lines)
    if re.search(T, row):
        return None          # 昼夜2回など、いつもと違う時刻の日は人が見る
    t = re.search(rf"open\s*{T}\s*,\s*Live\s*{T}", page, re.I)
    p = re.search(r"MC\s*([\d,]+)円", row) or re.search(r"記載のないものは\s*¥\s*([\d,]+)", page)
    return {"open": t.group(1), "start": t.group(2), "price": yen(p.group(1))} if t and p else None


def parse_alfie(lines, d):
    b = day_block(lines, rf"{d.day} ?\({WD_EN[d.weekday()]}\)", r"\d{1,2} ?\((mon|tue|wed|thu|fri|sat|sun)\)|\[凡例\]")
    if not b or ME not in " ".join(b).replace(" ", ""):
        return None
    t = re.search(rf"開店:\s*{T}.{{0,3}}演奏:\s*{T}", " ".join(lines))
    p = re.findall(r"¥\s*([\d,]+)", " ".join(b))
    return {"open": t.group(1), "start": t.group(2), "price": yen(p[0])} if t and len(p) == 1 else None


def parse_pitinn(lines, d):
    b = day_block(lines, rf"{d.month}/{d.day} {WD_EN[d.weekday()]}", r"\d{1,2}/\d{1,2} (mon|tue|wed|thu|fri|sat|sun)")
    if not b or ME not in " ".join(b).replace(" ", ""):
        return None
    row = " ".join(b)
    t = re.search(rf"Open\s*{T}\s*/\s*Start\s*{T}", row, re.I)
    p = re.findall(r"¥\s*([\d,]+)\+税\(1DRINK付\)", row)
    return {"open": t.group(1), "start": t.group(2), "price": yen(p[0]) + "+税(1DRINK付)"} if t and len(p) == 1 else None


def source(g):
    d = dt.date.fromisoformat(g["date"])
    if g.get("shop") == "ms":
        return f"http://artjazz-ms.com/{d:%y%m}.html", parse_ms
    if g.get("shop") == "alfie":
        return f"https://alfie.tokyo/schedule/{d:%Y%m}.html", parse_alfie
    if g.get("shop") == "pitinn" and g.get("link"):
        return g["link"], parse_pitinn
    return None, None


def fill(g, got):
    """空いている項目だけ埋める。時刻・料金・メンバーがそろえば告知の候補に入れる。"""
    for k, v in got.items():
        if not g.get(k):
            g[k] = v
    times = f"Open {g['open']} / Start {g['start']}"
    if g.get("en"):
        g["en"]["times"] = g["en"].get("times") or times
        g["en"]["price"] = g["en"].get("price") or g["price"].replace("+税(1DRINK付)", " + tax (1 drink included)")
    if g.get("info"):
        g["info"]["line"] = g["info"].get("line") or f"{times} {g['price']}"
    if g.get("members") and g.get("reserve") and g.get("link"):
        g["ready"] = True
        g.pop("check", None)
    else:
        g["check"] = "メンバー・予約方法・リンクのうち空いているものを確認（時刻と料金は公式ページから入れた）"


def warn(mark, text):
    """alerts.md に1回だけ知らせる。"""
    path = os.path.join(ROOT, "post-queue", "alerts.md")
    try:
        old = open(path, encoding="utf-8").read()
    except OSError:
        old = ""
    if mark in old:
        return
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"- {dt.datetime.now(JST):%m/%d %H:%M} {mark}：{text}\n")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--dry-run", action="store_true")
    o = a.parse_args()
    data = json.load(open(GIGS, encoding="utf-8"))
    today, pages, changed = dt.datetime.now(JST).date(), {}, False
    for g in data["gigs"]:
        d = dt.date.fromisoformat(g["date"])
        if not g.get("announce", True) or not 0 <= (d - today).days <= HORIZON:
            continue
        filled = g.get("ready") or (g.get("start") and g.get("price"))  # 埋まっている分は、お店のページと食い違わないかだけ見る
        url, parse = source(g)
        if not url:
            continue
        if url not in pages:
            try:
                pages[url] = fetch(url)
            except Exception as e:  # noqa: BLE001  ページが無い・つながらないときは次の日にまた見る
                pages[url] = None
                print(f"{url}：読めなかった（{type(e).__name__}）")
        got = parse(pages[url], d) if pages[url] else None
        if filled:
            diff = [f"{k}：一覧 {g[k]} / お店 {v}" for k, v in (got or {}).items() if k in ("start", "price") and g.get(k) and re.sub(r"\D", "", g[k]) != re.sub(r"\D", "", v)]
            if diff and not o.dry_run:
                warn(f"gigfill {g['date']}（{got.get('start')} {got.get('price')}）", f"{g['date']} {g['venue']}の時刻・料金がお店のページと違います（{'、'.join(diff)}）。書き換えていません")
            for x in diff:
                print(f"{g['date']} {g['venue']}：食い違い {x}")
            continue
        if not got:
            print(f"{g['date']} {g['venue']} {g['name']}：公式ページにまだないか、書き方がいつもと違う")
            continue
        fill(g, got)
        changed = True
        print(f"{g['date']} {g['venue']} {g['name']}：{got}")
    if changed and not o.dry_run:
        with open(GIGS, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main()
