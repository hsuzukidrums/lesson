"""ジェットカット: 話の間・無音・口ぐせを詰める。演奏の区間は詰めない。

考え方(これまでの jet.py と長尺の標準を一つにしたもの)
1. 10ms ごとの音の大きさから「声がある所」を拾う。基準の大きさは素材ごとに自動で決める。
2. 聞き取った言葉は、途中で切らないよう必ず丸ごと残す(セリフが途中で切れる失敗を防ぐ)。
3. 口ぐせ(えー・えっと・あのー…)は、前後が静かで切っても言葉が欠けない時だけ切る。
4. 切れ目は前後に少し余白をつけ、映像のコマの境目にそろえる。
"""
import numpy as np

from . import rules
from .common import frames_db, load_pcm


def _norm(w):
    return w.replace("、", "").replace("。", "").replace("…", "").replace("ー", "ー").strip()


def is_filler(w):
    t = _norm(w)
    return t in rules.FILLERS or (len(t) >= 2 and set(t) <= set("えーっとあのうんまぁそ") and t[0] in "えあうんま" and "ー" in t)


def auto_threshold(db):
    v = db[db > -90]
    if len(v) < 10:
        return -40.0
    floor = np.percentile(v, 10)
    speech = np.percentile(v, 90)
    return float(max(floor + 8, speech - 30, -62))


def keep_ranges(src, a, b, words=(), strength="ふつう", fps=30.0, remove_fillers=True, thr=None, log=None):
    """元動画の a〜b 秒(話の区間)から、残す区間 [[s,e],...] を返す。"""
    P = rules.JET.get(strength, rules.JET["ふつう"])
    sr = 16000
    lead = 0.5
    x = load_pcm(src, start=max(0, a - lead), dur=(b - a) + 2 * lead, sr=sr, mono=True)
    t0 = max(0, a - lead)
    db = frames_db(x, sr)
    if thr is None:
        thr = auto_threshold(db)
    hop = 0.01
    on = db > thr
    n = len(on)
    # 言葉を丸ごと残す / 口ぐせは消す
    fill = np.zeros(n, bool)
    kill = np.zeros(n, bool)
    for s, e, w in words:
        i0, i1 = int((s - t0) / hop), int(np.ceil((e - t0) / hop))
        i0, i1 = max(0, i0), min(n, i1)
        if i1 <= i0:
            continue
        if remove_fillers and is_filler(w):
            # 前後 60ms が静かなときだけ切る(言葉の頭やおしりを削らない)
            pre = db[max(0, i0 - 6):i0]
            post = db[i1:i1 + 6]
            if (len(pre) == 0 or pre.min() < thr) and (len(post) == 0 or post.min() < thr):
                kill[i0:i1] = True
                continue
        fill[i0:i1] = True
    keep = (on | fill) & ~kill
    # 区間にする
    rs, s = [], None
    for i, k in enumerate(list(keep) + [False]):
        if k and s is None:
            s = i
        if not k and s is not None:
            rs.append([t0 + s * hop, t0 + i * hop])
            s = None
    rs = [r for r in rs if r[1] - r[0] >= 0.06 and a - 0.05 <= (r[0] + r[1]) / 2 <= b + 0.05]
    merged = []
    for r in rs:
        if merged and r[0] - merged[-1][1] < P["gap"]:
            merged[-1][1] = r[1]
        else:
            merged.append(list(r))
    out = []
    for r0, r1 in merged:
        s_ = max(a - 0.25, r0 - P["pad0"])
        e_ = min(b + 0.25, r1 + P["pad1"])
        s_ = round(s_ * fps) / fps
        e_ = round(e_ * fps) / fps
        if out and s_ <= out[-1][1]:
            out[-1][1] = max(out[-1][1], e_)
        elif e_ > s_:
            out.append([s_, e_])
    if log:
        tot = sum(e - s for s, e in out)
        log(f"  ジェットカット {a:.1f}〜{b:.1f}秒: {b - a:.1f}秒 → {tot:.1f}秒（{len(out)}か所）基準 {thr:.0f}dB")
    return out


def plan_ranges(src, parts, words, strength="ふつう", fps=30.0, remove_fillers=True, log=None):
    """parts: [{"s":..,"e":..,"kind":"talk"|"play"}...] 出す順。
    返り値: 区間 [[s,e,kind],...]。演奏(play)はそのまま、話(talk)はジェットカット。"""
    res = []
    for p in parts:
        a, b = float(p["s"]), float(p["e"])
        if p.get("kind") == "play":
            res.append([round(a * fps) / fps, round(b * fps) / fps, "play"])
        else:
            ws = [w for w in words if w[1] > a - 0.05 and w[0] < b + 0.05]
            for s, e in keep_ranges(src, a, b, ws, strength, fps, remove_fillers, log=log):
                res.append([s, e, "talk"])
    return res
