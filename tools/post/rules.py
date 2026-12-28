"""投稿前の点検（プロジェクトの決まりごとを機械で確かめる）。合わないものは投稿しない。
決まりが増えたらここに足す。"""
import datetime as dt
import re

KINDS = {
    "instagram": {"reel", "trial", "story", "image"},
    "facebook": {"video", "text", "photo"},
    "threads": {"text", "image", "video"},
    "x": {"text", "video", "image"},
}
NEEDS_MEDIA = {"reel", "trial", "story", "image", "video", "photo"}
JP = re.compile(r"[぀-ヿ㐀-䶿一-鿿＀-￯　-〿]")  # かな・漢字・全角（かっこ・コロン・数字など U+FF00〜FFEF）
URL = re.compile(r"https?://|www\.", re.I)

# 表記の決まり（誤 → 正）
WRONG_NAMES = [
    (re.compile(r"山田晃路"), "山田晃道"),
    (re.compile(r"\bKoji\b"), "Terumichi（山田晃道さん）"),
    (re.compile(r"池戸裕太"), "池戸祐太"),
    (re.compile(r"渡辺修二"), "渡邊修二"),
    (re.compile(r"(?i:Beboplicity)(?<!BeBoplicity)"), "BeBoplicity"),  # BとBは大文字
]


WD_JA = "月火水木金土日"
WD_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DATE_JA = re.compile(r"(\d{1,2})/(\d{1,2})\s*[\(（]\s*([月火水木金土日]|Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\s*[\)）]")
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DATE_EN = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})\b(?!\s*[,:]?\s*\d{4})")
DRINK = re.compile(r"ドリンク|drink", re.I)
DRINK_OK = re.compile(r"\(1DRINK付\)|\(1 drink included\)")


def _resolve(at_date, m, d):
    """M/D を、出す日に近い年の日付にする（12月に出す 1/10 は来年）。"""
    try:
        x = dt.date(at_date.year, m, d)
    except ValueError:
        return None
    if (x - at_date).days < -180:
        try:
            x = dt.date(at_date.year + 1, m, d)
        except ValueError:
            return None
    return x


def date_errors(alltext, at):
    """文の中の日付が、出す日より前（過ぎたライブ）でないか、曜日が合っているか。"""
    out = []
    try:
        at_date = dt.datetime.fromisoformat(at).date()
    except (ValueError, TypeError):
        return out
    for mm in DATE_JA.finditer(alltext):
        m, d, wd = int(mm.group(1)), int(mm.group(2)), mm.group(3)
        x = _resolve(at_date, m, d)
        if not x:
            continue
        want = WD_JA[x.weekday()] if wd in WD_JA else WD_EN[x.weekday()]
        if wd != want:
            out.append(f"曜日の誤り「{mm.group(0)}」（{x:%Y-%m-%d} は{WD_JA[x.weekday()]}曜日）")
        elif x < at_date:
            out.append(f"過ぎたライブが入っている「{mm.group(0)}」（出す日は {at_date}）")
    for mm in DATE_EN.finditer(alltext):
        m, d = MONTHS.index(mm.group(1)) + 1, int(mm.group(2))
        x = _resolve(at_date, m, d)
        before = alltext[:mm.start()][-40:]
        past_phrase = re.search(r"(from our|from the|recorded|filmed|taken|last|archive|back in|since)\b[\w\s,']{0,25}$", before, re.I)
        if x and x < at_date and not past_phrase:
            out.append(f"過ぎた日付「{mm.group(0)}」（出す日は {at_date}）")
    return out


def drink_errors(alltext):
    """ドリンクは書かない決まり。PIT INN のブロックだけ「(1DRINK付)」「(1 drink included)」の形で書く。"""
    out = []
    for block in re.split(r"\n\s*\n", alltext):
        if not DRINK.search(block):
            continue
        rest = DRINK_OK.sub("", block)
        if DRINK.search(rest):
            out.append("ドリンクの書き方が決まりと違う（PIT INN 以外は書かない。PIT INN は「(1DRINK付)」「(1 drink included)」の形だけ）")
        elif not re.search(r"pit\s*inn", block, re.I):
            out.append("PIT INN 以外の会場の文にドリンクが入っている（書かない決まり）")
    return out


PLUS_LIVE = re.compile(r"\[Live Archive\]|ライブ映像アーカイブ")
BAND_NAMES = re.compile(r"(Erisa\s+Itaya|Erisa|板谷薫)(?!\s*(Band|バンド))")
MARI_WRONG = re.compile(r"Hayami\s+Mari")
DONATION = re.compile(r"donation|pay[\s-]*what[\s-]*you", re.I)


def upcoming_dates(alltext, at):
    """文の中の M/D（出す日以降のもの）の数。"""
    try:
        at_date = dt.datetime.fromisoformat(at).date()
    except (ValueError, TypeError):
        return 0
    n = 0
    for mm in re.finditer(r"(?<![\d/.])(\d{1,2})/(\d{1,2})(?![\d/])", alltext):
        x = _resolve(at_date, int(mm.group(1)), int(mm.group(2)))
        if x and x >= at_date:
            n += 1
    return n


def texts(it):
    return [it.get(k) or "" for k in ("caption", "text", "reply", "title")]


def weighted_len(text):
    text = re.sub(r"https?://\S+", "x" * 23, text)
    n = 0
    for ch in text:
        cp = ord(ch)
        light = (cp <= 0x10FF or 0x2000 <= cp <= 0x200D or 0x2010 <= cp <= 0x201F or 0x2032 <= cp <= 0x2037)
        n += 1 if light else 2
    return n


def check(it):
    """合わない点の一覧。点検そのものが落ちる書き方も「合わない」にする（1件の間違いで全部を止めない）。"""
    try:
        at = it.get("at")
        if at and not (re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)?", str(at))
                       and dt.datetime.fromisoformat(str(at))):
            return ["時刻（at）の書き方が違う（YYYY-MM-DDTHH:MM）"]
        return _check(it)
    except ValueError:
        return ["時刻（at）の書き方が違う（YYYY-MM-DDTHH:MM）"]
    except Exception as x:  # noqa: BLE001
        return [f"点検できない書き方（{type(x).__name__}）"]


def _check(it):
    e = []
    p, k = it.get("platform"), it.get("kind")
    if p not in KINDS:
        return [f"platform が不明: {p}"]
    if k not in KINDS[p]:
        e.append(f"{p} の kind は {sorted(KINDS[p])} のどれか（今: {k}）")
    if not str(it.get("ok") or "").strip():
        e.append("鈴木さんのOKの記録（ok）がない。OK前の投稿は置かない決まり")
    if not it.get("at"):
        e.append("時刻（at）がない")
    if k in NEEDS_MEDIA and not it.get("media") and not (k == "story" and it.get("reel_id")):
        e.append("動画・画像（media）がない")
    m = it.get("media") or ""
    if "://" in m and not m.startswith("https://hsuzukidrums.github.io/lesson/"):
        e.append("media のURLは https://hsuzukidrums.github.io/lesson/ のものだけ（それ以外はDropboxのパス）")
    body = it.get("caption") if p in ("instagram",) else it.get("text") or it.get("caption")
    if k != "story" and not (body or "").strip():
        e.append("本文がない")

    alltext = "\n".join(texts(it))
    for rx, right in WRONG_NAMES:
        if rx.search(alltext):
            e.append(f"表記の誤り「{rx.search(alltext).group(0)}」→「{right}」")
    if "Electric BeBoplicity Band" in alltext and not re.search(r"Electric BeBoplicity Band \(EBBB\)", alltext):
        e.append("バンド名は「Electric BeBoplicity Band (EBBB)」と (EBBB) まで付ける")
    if BAND_NAMES.search(alltext):
        e.append(f"「{BAND_NAMES.search(alltext).group(1)}」の後ろに Band を付ける決まり（Erisa … Band / 板谷薫 … Band）")
    if MARI_WRONG.search(alltext):
        e.append("Mari Hayami の並び（「Hayami Mari」ではなく「Mari Hayami」）")
    if p == "instagram" and DONATION.search(alltext):
        e.append("インスタの英語で donation / pay what you は使わない（投げ銭は tips）")
    if it.get("content") == "talk" and p in ("instagram", "x"):
        e.append("トーク系の動画はインスタと本人Xには出さない決まり")
    if p in ("instagram", "x") and it.get("kind") in ("reel", "trial", "video") and PLUS_LIVE.search(alltext) \
            and not upcoming_dates(alltext, it.get("at")):
        e.append("ライブ映像の投稿には今後のライブの告知を入れる決まり（出す日以降の日付がない）")
    e += date_errors(alltext, it.get("at"))
    e += drink_errors(alltext)
    if re.search(r"(^|\s)@\w", alltext):
        e.append("@ での名前の付け足し（タグ付け）はしない決まり")

    if p == "instagram" and JP.search(alltext):
        e.append(f"インスタは英語だけ。日本語が入っている: 「{JP.search(alltext).group(0)}」")
    if p == "threads" and URL.search(alltext):
        e.append("Threads にはリンクを載せない決まり")
    if p == "x":
        if weighted_len(it.get("text") or "") > 280:
            e.append(f"X の本文が長すぎ（{weighted_len(it.get('text') or '')}/280）")
        if it.get("announce") and not re.search(r"T0?8:", it.get("at") or ""):
            e.append("本人Xのライブ告知は朝8時台に出す決まり")
    if p == "x" and k == "video" and not (it.get("media") or "").lower().endswith(".mp4"):
        e.append("X の動画は mp4")
    if p == "x" and k == "image" and not re.search(r"\.(jpe?g|png)$", it.get("media") or "", re.I):
        e.append("X の画像は jpg か png")
    if it.get("reply_to") and not (p == "x" and k == "text" and re.fullmatch(r"\d{10,25}", str(it["reply_to"]))):
        e.append("reply_to は本人Xの文だけの投稿で、返信先の投稿の番号を書く")
    return e
