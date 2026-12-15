"""字幕づくり: 聞き取った言葉を、話したとおりに(要約・言い換えなし)短いまとまりに分ける。
口ぐせ(えー等)は字幕に出さない。句読点「、。」は出さず、「？」は残す。
1枚は 1行11文字前後・2行まで、最短0.7秒。切り替わりが速すぎないようにする。"""
from .jetcut import is_filler

LINE = 11
MIN_DUR = 0.7
MAX_CHARS = 20


def _clean(w):
    return w.replace("。", "").replace("、", " ").replace(",", " ").replace(".", "").strip()


def wrap(text):
    text = text.strip()
    if len(text) <= LINE + 1:
        return text
    # 2行に分ける: 空白か真ん中付近
    mid = len(text) // 2
    best = None
    for i, c in enumerate(text):
        if c == " " and (best is None or abs(i - mid) < abs(best - mid)):
            best = i
    if best is not None and abs(best - mid) <= 5:
        return text[:best].strip() + "\n" + text[best + 1:].strip()
    # 助詞のあとで切る
    for d in range(0, mid):
        for i in (mid + d, mid - d):
            if 0 < i < len(text) and text[i - 1] in "はがをにでとものへてたしかねよ":
                return text[:i] + "\n" + text[i:]
    return text[:mid] + "\n" + text[mid:]


def build(ranges, words, fps=30.0):
    """ranges: [[s,e,kind],...] 出す順(元動画の秒)。words: [[s,e,w],...] 元動画の秒。
    返り値: [{"t":出力秒,"e":出力秒,"text":"..","src":元秒}] 話の区間だけ。"""
    caps = []
    pos = 0.0
    for s, e, kind in ranges:
        if kind == "talk":
            ws = [w for w in words if w[0] >= s - 0.08 and w[1] <= e + 0.08 and (w[0] + w[1]) / 2 < e]
            cur = None
            for ws_, we_, w in ws:
                if is_filler(w):
                    continue
                t = _clean(w)
                if not t:
                    continue
                ot = pos + max(0.0, ws_ - s)
                oe = pos + min(e - s, we_ - s)
                brk = cur is not None and (
                    len(cur["text"]) + len(t) > MAX_CHARS or
                    (ot - cur["e"] > 0.35 and len(cur["text"]) >= 4) or
                    (cur["text"].endswith(("？", "?")) and len(cur["text"]) >= 4))
                if cur is None or brk:
                    if cur:
                        caps.append(cur)
                    cur = {"t": ot, "e": oe, "text": t, "src": ws_}
                else:
                    cur["text"] += t if not (cur["text"][-1:].isascii() and t[:1].isascii()) else " " + t
                    cur["e"] = oe
            if cur:
                caps.append(cur)
        pos += e - s
    # 短すぎるものは次とまとめる / 表示は次の字幕まで伸ばす(区間内)
    out = []
    for c in caps:
        if out and (c["t"] - out[-1]["t"] < MIN_DUR) and len(out[-1]["text"]) + len(c["text"]) <= MAX_CHARS + 6:
            out[-1]["text"] += c["text"]
            out[-1]["e"] = c["e"]
        else:
            out.append(dict(c))
    for i, c in enumerate(out):
        nxt = out[i + 1]["t"] if i + 1 < len(out) else c["e"] + 0.6
        c["e"] = max(c["e"] + 0.25, c["t"] + MIN_DUR)
        c["e"] = min(c["e"], nxt) if nxt - c["e"] < 0.5 else c["e"]
        c["text"] = wrap(c["text"].replace("  ", " "))
        c["t"] = round(c["t"], 2)
        c["e"] = round(c["e"], 2)
    return out
