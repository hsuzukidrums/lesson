"""字幕づくり: 聞き取った言葉を、話したとおりに(要約・言い換えなし)短いまとまりに分ける。
- 口ぐせ(えー等)は字幕に出さない。句読点「、。」は出さず、「？」は残す。
- 区切りは文節(BudouX)の切れ目だけ。言葉の途中では切らない。
- 1枚は 1行10文字前後・2行まで。話の間(0.35秒以上)では必ず次の字幕にする。
- 1枚は最短0.7秒。切り替わりが速すぎないようにする。"""
import re

from . import rules
from .jetcut import is_filler


def fix_text(t):
    for a, b in rules.CAP_FIX:
        t = re.sub(a, b, t)
    return t

LINE = 10
MAX_LINES = 2
MIN_DUR = rules.CAP_MIN_SHOW
PAUSE = 0.35

try:
    import budoux
    _parser = budoux.load_default_japanese_parser()
except Exception:  # 無いときは記号と助詞で切る
    _parser = None


def _clean(w):
    return w.replace("。", "").replace("、", "").replace(",", "").replace(".", "").replace(" ", "").strip()


def phrases(text):
    if _parser:
        return [p for p in _parser.parse(text) if p]
    out, cur = [], ""
    for c in text:
        cur += c
        if c in "はがをにでともへてたしかねよ？" and len(cur) >= 2:
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return out


def _pack(ph):
    """文節のリストを、2行まで・1行LINE文字前後の字幕に詰める。返り値: [(文節の数, "1行目\n2行目")]"""
    res = []
    i = 0
    while i < len(ph):
        lines = [""]
        j = i
        while j < len(ph):
            p = ph[j]
            if len(lines[-1]) + len(p) <= LINE + 1 or not lines[-1]:
                lines[-1] += p
            elif len(lines) < MAX_LINES:
                lines.append(p)
            else:
                break
            j += 1
        res.append((j - i, "\n".join(lines)))
        i = j
    return res


def build(ranges, words, fps=30.0):
    """ranges: [[s,e,kind],...] 出す順(元動画の秒)。words: [[s,e,w],...] 元動画の秒。
    返り値: [{"t":出力秒,"e":出力秒,"text":"..","src":元秒}] 話の区間だけ。"""
    caps = []
    pos = 0.0
    for s, e, kind in ranges:
        if kind == "talk":
            ws = [w for w in words if w[0] >= s - 0.08 and w[1] <= e + 0.08 and (w[0] + w[1]) / 2 < e]
            # 話の間で文に分ける。1文字ずつの時刻を持つ
            sents, cur = [], []
            last_end = None
            for ws_, we_, w in ws:
                if is_filler(w):
                    continue
                t = _clean(w)
                if not t:
                    continue
                if cur and last_end is not None and ws_ - last_end > PAUSE:
                    sents.append(cur)
                    cur = []
                n = len(t)
                for k, ch in enumerate(t):
                    a = ws_ + (we_ - ws_) * k / n
                    cur.append((ch, a, ws_ + (we_ - ws_) * (k + 1) / n))
                last_end = we_
                if t.endswith(("？", "?")):
                    sents.append(cur)
                    cur = []
                    last_end = None
            if cur:
                sents.append(cur)
            for chars in sents:
                text = "".join(c for c, _, _ in chars)
                ph = phrases(text)
                idx = 0
                k = 0
                bounds = []
                for p in ph:
                    bounds.append((idx, idx + len(p)))
                    idx += len(p)
                for cnt, tx in _pack(ph):
                    a = bounds[k][0]
                    b = bounds[k + cnt - 1][1] - 1
                    k += cnt
                    ta, tb = chars[a][1], chars[min(b, len(chars) - 1)][2]
                    caps.append({"t": pos + max(0.0, ta - s), "e": pos + min(e - s, tb - s), "text": tx, "src": ta})
        pos += e - s
    # 表示は次の字幕まで伸ばす(短い間なら)。最短 MIN_DUR
    out = []
    for c in caps:
        if out and c["t"] - out[-1]["t"] < 0.35 and len(out[-1]["text"]) + len(c["text"]) <= LINE * MAX_LINES:
            out[-1]["text"] += c["text"]
            out[-1]["e"] = c["e"]
        else:
            out.append(dict(c))
    for i, c in enumerate(out):
        nxt = out[i + 1]["t"] if i + 1 < len(out) else c["e"] + 0.6
        e_ = max(c["e"] + 0.2, c["t"] + MIN_DUR)
        if nxt - c["e"] < 0.6:
            e_ = nxt
        c["e"] = round(min(e_, nxt), 2)
        c["t"] = round(c["t"], 2)
    return out


def from_source(ranges, caps_src):
    """人が直した字幕(元動画の秒で始まりだけ持つ)を、ジェットカット後の時刻に移す(12/16 役割分担)。
    caps_src: [{"s":元秒,"text":".."}...] 時間順。text が空の所は字幕なし(演奏など)。
    字幕は次の字幕の始まり(なければ最後)まで出す。切られた所に始まりが落ちたら、次に残っている所から。"""
    def to_out(x):
        pos = 0.0
        for s, e, _k in ranges:
            if x < e - 1e-3:
                return pos + max(0.0, x - s)
            pos += e - s
        return pos
    total = sum(e - s for s, e, _k in ranges)
    pts = sorted(caps_src, key=lambda c: c["s"])
    out = []
    for i, c in enumerate(pts):
        t = to_out(c["s"])
        e = to_out(pts[i + 1]["s"]) if i + 1 < len(pts) else total
        txt = (c.get("text") or "").replace("\\N", "\n")
        if txt.strip() and e - t > 0.05:
            out.append({"t": round(t, 3), "e": round(e, 3), "text": txt, "src": c["s"]})
    return out


def _kana(t):
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in t)


def _nz(t):
    t = (t or "").replace("\\N", "").replace("\n", "")
    return _kana(re.sub(r"[\s、。，,.？?！!「」『』（）()…・ー〜~]", "", t))


def _best_start(text, words, around, lo=1.5, hi=4.0):
    """字幕の文の頭が、聞き取った言葉のどこから始まるか(いちばん似ている所)を探す。見つからなければ None"""
    import difflib
    head = _nz(text)[:5]
    if len(head) < 2:
        return None
    best = None
    for i, w in enumerate(words):
        if not (around - lo <= w[0] <= around + hi):
            continue
        cat = ""
        for w2 in words[i:i + 6]:
            cat += _nz(w2[2])
            if len(cat) >= len(head) + 2:
                break
        r = difflib.SequenceMatcher(None, head, cat[:len(head) + 1]).ratio()
        score = r - 0.03 * abs(w[0] - around)
        if r >= 0.55 and (best is None or score > best[0]):
            best = (score, w[0])
    return best[1] if best else None


def snap_starts(caps_src, words):
    """人が直した字幕(元の秒)の出る時刻を、実際に声が出た時刻に合わせる(12/16 鈴木さん「位置が合ってない」)。
    文は変えない。見つからない字幕は元の秒のまま。"""
    out = []
    for c in caps_src:
        s = c["s"]
        if (c.get("text") or "").strip() and words:
            t = _best_start(c["text"], words, s)
            if t is not None:
                s = round(t, 3)
        out.append(dict(c, s=s))
    return out


def sync_check(caps, words, tol=0.3):
    """書き出した動画の音を聞き取り、各字幕の出る時刻が声と tol 秒以内に合っているか。
    caps: [[t,e,text],...](仕上がりの秒)。返り値: 合っていない字幕の一覧"""
    bad = []
    for t, e, x in caps:
        v = _best_start(x, words, t, lo=3.0, hi=3.0)
        if v is None:
            bad.append({"text": x.replace("\n", "／"), "at": round(t, 2), "voice": None})
        elif abs(v - t) > tol:
            bad.append({"text": x.replace("\n", "／"), "at": round(t, 2), "voice": round(v, 2)})
    return bad


_COUNT = {"ワン", "ツー", "スリー", "フォー", "1", "2", "3", "4", "いち", "に", "さん", "し", "よん", "せーの", "はい"}


def gap_check(caps, words, dur, tail=0.0, min_words=4, min_sec=1.0):
    """字幕の抜け(12/20 鈴木さんOKの方針「機械でできる点検」)。
    声(聞き取った言葉)があるのに、どの字幕も出ていない所を探す。口ぐせと、最後の生徒募集の間は数えない。
    返り値: [{"t":始め, "e":終わり, "text":聞き取った言葉}]。min_words 語以上かつ min_sec 秒以上続く所だけ。"""
    from .jetcut import is_filler
    end = dur - (tail or 0.0)
    pad = 0.15
    def covered(m):
        return any(t - pad <= m <= e + pad for t, e, _ in caps)
    out, run = [], []
    for w in words:
        s, e, x = float(w[0]), float(w[1]), str(w[2]).strip()
        if not _nz(x) or is_filler(x) or _nz(x) in {_nz(c) for c in _COUNT}:
            continue
        m = (s + e) / 2
        if m >= end:
            break
        if covered(m) or (run and s - run[-1][1] > 1.0):
            if run:
                out.append(run)
            run = []
        if not covered(m):
            run.append((s, e, x))
    if run:
        out.append(run)
    res = []
    for r in out:
        if len(r) >= min_words and r[-1][1] - r[0][0] >= min_sec:
            res.append({"t": round(r[0][0], 2), "e": round(r[-1][1], 2), "text": "".join(x for _, _, x in r)[:30]})
    return res
