"""投稿前の点検（プロジェクトの決まりごとを機械で確かめる）。合わないものは投稿しない。
決まりが増えたらここに足す。"""
import re

KINDS = {
    "instagram": {"reel", "trial", "story", "image"},
    "facebook": {"video", "text", "photo"},
    "threads": {"text", "image", "video"},
    "x": {"text", "video"},
}
NEEDS_MEDIA = {"reel", "trial", "story", "image", "video", "photo"}
JP = re.compile(r"[぀-ヿ㐀-䶿一-鿿ｦ-ﾟ　-〿]")
URL = re.compile(r"https?://|www\.", re.I)

# 表記の決まり（誤 → 正）
WRONG_NAMES = [
    (re.compile(r"山田晃路"), "山田晃道"),
    (re.compile(r"\bKoji\b"), "Terumichi（山田晃道さん）"),
    (re.compile(r"池戸裕太"), "池戸祐太"),
    (re.compile(r"渡辺修二"), "渡邊修二"),
    (re.compile(r"(?i:Beboplicity)(?<!BeBoplicity)"), "BeBoplicity"),  # BとBは大文字
]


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
    if re.search(r"(^|\s)@\w", alltext):
        e.append("@ での名前の付け足し（タグ付け）はしない決まり")

    if p == "instagram" and JP.search(alltext):
        e.append(f"インスタは英語だけ。日本語が入っている: 「{JP.search(alltext).group(0)}」")
    if p == "threads" and URL.search(alltext):
        e.append("Threads にはリンクを載せない決まり")
    if p == "x":
        if weighted_len(it.get("text") or "") > 280:
            e.append(f"X の本文が長すぎ（{weighted_len(it.get('text') or '')}/280）")
        if it.get("announce") and not re.search(r"T12:", it.get("at") or ""):
            e.append("本人Xのライブ告知は昼12時台に出す決まり")
    if p == "x" and k == "video" and not (it.get("media") or "").lower().endswith(".mp4"):
        e.append("X の動画は mp4")
    return e
