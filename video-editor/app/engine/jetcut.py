"""ジェットカット: 話の間・無音・口ぐせを詰める。演奏の区間は詰めない。

考え方(これまでの jet.py と長尺の標準を一つにしたもの)
1. 10ms ごとの音の大きさから「声がある所」を拾う。基準の大きさは素材ごとに自動で決める。
2. 聞き取った言葉は、途中で切らないよう必ず丸ごと残す(セリフが途中で切れる失敗を防ぐ)。
3. 口ぐせ(えー・えっと・あのー…)は、前後が静かで切っても言葉が欠けない時だけ切る。
4. 切れ目は前後に少し余白をつけ、映像のコマの境目にそろえる。
5. 小さい「っ」(促音)の無音は言葉の一部。「振っ|て」のように聞き取りが分かれても、
   その間は絶対に詰めない(12/16 3番「振って」が「ふてて」に聞こえた失敗)。
6. 言葉の頭・おしりの小さな音(子音の立ち上がり・息)は、声の基準より低くても残す。
"""
import numpy as np

from . import rules
from .common import frames_db, load_pcm


def _norm(w):
    return w.replace("、", "").replace("。", "").replace("…", "").replace("ー", "ー").strip()


SOKUON = "っッ"


def is_filler(w):
    t = _norm(w)
    return t in rules.FILLERS or (len(t) >= 2 and set(t) <= set("えーっとあのうんまぁそ") and t[0] in "えあうんま" and "ー" in t)


SOFT_FILLERS = ("なんか", "その", "こう", "ね")   # 意味のある言葉にもなるので、前後が両方とも静かなときだけ切る(12/18)


def merge_fillers(words, gap=0.15):
    """聞き取りが「え」「ー」「と」のように1字ずつに分けた口ぐせを、ひとまとまりにする(12/18 えー・あのー・えっとが残っていた)。
    戻り値は words と同じ形で、口ぐせになったまとまりには4つ目に "F"(必ず切る) か "S"(静かなら切る) が付く。"""
    ws = sorted(words)
    out, i = [], 0
    while i < len(ws):
        hit = None
        txt = ""
        for j in range(i, min(len(ws), i + 5)):
            if j > i and ws[j][0] - ws[j - 1][1] > gap:
                break
            txt += _norm(ws[j][2])
            if is_filler(txt) and not (txt in ("あの", "その") and j + 1 < len(ws) and ws[j + 1][0] - ws[j][1] < 0.12):
                hit = (j, "F", txt)      # 「あの」「その」はすぐ次の言葉が続くと「あの人」などなので切らない
            elif txt in SOFT_FILLERS:
                hit = (j, "S", txt)
        if hit:
            j, k, tx = hit
            out.append([ws[i][0], ws[j][1], tx, k])
            i = j + 1
        else:
            out.append(list(ws[i][:3]))
            i += 1
    return out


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
    nfill = 0
    for wd in (merge_fillers(words) if remove_fillers else words):
        s, e, w = wd[:3]
        kind = wd[3] if len(wd) > 3 else None
        i0, i1 = int((s - t0) / hop), int(np.ceil((e - t0) / hop))
        i0, i1 = max(0, i0), min(n, i1)
        if i1 <= i0:
            continue
        if not kind:
            m = int(rules.JET_WORD_MARGIN / hop)
            i0, i1 = max(0, i0 - m), min(n, i1 + m)
        else:
            # 口ぐせ: 前後 60ms が静かな側はそのまま切る。静かでない側(すぐ言葉が続く)は 40ms 内側で切り、隣の言葉を削らない(12/18)
            pre = db[max(0, i0 - 6):i0]
            post = db[i1:i1 + 6]
            qa = len(pre) == 0 or pre.min() < thr
            qb = len(post) == 0 or post.min() < thr
            if kind == "F" or (qa and qb):
                k0 = i0 if qa else i0 + 4
                k1 = i1 if qb else i1 - 4
                if k1 - k0 >= 15:     # 0.15秒以上残るときだけ
                    kill[k0:k1] = True
                    nfill += 1
                    continue
        fill[i0:i1] = True
    if log and nfill:
        log(f"  口ぐせ(えー・あのー・えっと など)を {nfill}か所切りました")
    # 小さい「っ」で終わる言葉(または「っ」をふくむ言葉)と次の言葉の間は詰めない
    ws = sorted(words)
    for (s0, e0, w0), (s1, e1, w1) in zip(ws, ws[1:]):
        t, u = _norm(w0), _norm(w1)
        if ((t and t[-1] in SOKUON) or (u and u[0] in SOKUON)) and 0 <= s1 - e0 <= 0.8:
            i0, i1 = max(0, int((e0 - t0) / hop) - 2), min(n, int(np.ceil((s1 - t0) / hop)) + 2)
            fill[i0:i1] = True
            kill[i0:i1] = False
    # 聞き取りが文字にしなかった短い声(「えー」「あのー」など)を切る(12/17)
    unworded = []
    if remove_fillers and words:
        lo, hi = rules.JET_UNWORDED
        q = int(rules.JET_UNWORDED_QUIET / hop)
        near = np.zeros(n, bool)
        for s, e, w in words:
            near[max(0, int((s - t0) / hop) - 10):min(n, int(np.ceil((e - t0) / hop)) + 10)] = True
        i = 0
        while i < n:
            if on[i]:
                j = i
                while j < n and on[j]:
                    j += 1
                d = (j - i) * hop
                if lo <= d <= hi and not near[i:j].any() and i - q >= 0 and j + q <= n \
                        and not on[i - q:i].any() and not on[j:j + q].any() and not fill[i:j].any():
                    kill[i:j] = True
                    unworded.append((t0 + i * hop, d))
                i = j
            else:
                i += 1
        if unworded and log:
            log("  口ぐせらしい声を切りました(聞き取りに文字がない短い声): " + "、".join(f"{t:.1f}秒({d:.1f}秒)" for t, d in unworded[:8]))
    keep = (on | fill) & ~kill
    # 言葉の頭・おしりの小さな音まで広げる(子音の立ち上がりや息の音を削らない)
    soft = db > (thr - rules.JET_SOFT_DB)
    mx = int(rules.JET_EDGE_MAX / hop)
    k2 = keep.copy()
    i = 0
    while i < n:
        if keep[i] and (i == 0 or not keep[i - 1]):
            j = i - 1
            while j >= 0 and i - j <= mx and soft[j] and not kill[j]:
                k2[j] = True
                j -= 1
        if keep[i] and (i == n - 1 or not keep[i + 1]):
            j = i + 1
            while j < n and j - i <= mx and soft[j] and not kill[j]:
                k2[j] = True
                j += 1
        i += 1
    keep = k2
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
        if out and s_ <= out[-1][1] + max(rules.JET_MIN_CUT, rules.JET_KEEP_SIL - P["pad0"] - P["pad1"]):   # ほんの少しだけ切るのは無意味でつっかえて聞こえるのでつなぐ
            out[-1][1] = max(out[-1][1], e_)
        elif e_ > s_:
            out.append([s_, e_])
    # 念のため: 小さい「っ」の後ろで切れていないかを見る
    for s0, e0, w0 in words:
        t = _norm(w0)
        if t and t[-1] in SOKUON:
            if any(abs(r[1] - e0) < 0.25 for r in out) and not any(r[0] <= e0 + 0.15 <= r[1] for r in out):
                if log:
                    log(f"  注意: 「{w0}」({e0:.2f}秒)の「っ」の後ろで切れています")
    if log:
        tot = sum(e - s for s, e in out)
        log(f"  ジェットカット {a:.1f}〜{b:.1f}秒: {b - a:.1f}秒 → {tot:.1f}秒（{len(out)}か所）基準 {thr:.0f}dB")
    return out


def plan_ranges(src, parts, words, strength="ふつう", fps=30.0, remove_fillers=True, log=None, drop_tail_talk=False):
    """parts: [{"s":..,"e":..,"kind":"talk"|"play"}...] 出す順。
    返り値: 区間 [[s,e,kind],...]。演奏(play)はそのまま、話(talk)はジェットカット。"""
    res = []
    # 最後の演奏のあとの話を入れない(drop_tail_talk=True のときだけ。12/16 2番の直し)
    kinds = [p.get("kind") for p in parts]
    if "play" in kinds and drop_tail_talk:
        last = max(i for i, k in enumerate(kinds) if k == "play")
        if last < len(parts) - 1 and log:
            log(f"  最後の演奏のあとの話（{len(parts) - 1 - last}か所）は入れません。演奏で終えます")
        parts = parts[:last + 1]
    for pi, p in enumerate(parts):
        a, b = float(p["s"]), float(p["e"])
        # 前後の区間とつながっている境目は1コマも抜かない(12/16 H9 1039.87/1039.90)
        join_prev = pi > 0 and abs(float(parts[pi - 1]["e"]) - a) < 0.05
        join_next = pi + 1 < len(parts) and abs(float(parts[pi + 1]["s"]) - b) < 0.05
        if p.get("keep"):   # 口ドラムなど、中の間を詰めない話(12/16 S9「ザン、ザン」の間)
            res.append([round(a * fps) / fps, round(b * fps) / fps, "talk"])
        elif p.get("kind") == "play":
            res.append([round(a * fps) / fps, round(b * fps) / fps, "play"])
        else:
            ws = [w for w in words if w[1] > a - 0.05 and w[0] < b + 0.05]
            # 区間の外には広げない。選んだ区間の中の間だけを詰める(12/16 動画編集プロフェッショナルとの役割分担)
            a_f, b_f = round(a * fps) / fps, round(b * fps) / fps
            kept = []
            for s, e in keep_ranges(src, a, b, ws, strength, fps, remove_fillers, log=log):
                s, e = max(s, a_f), min(e, b_f)
                if e - s >= 1.5 / fps:
                    kept.append([s, e, "talk"])
            if kept and join_prev:
                kept[0][0] = a_f
            if kept and join_next:
                kept[-1][1] = b_f
            res += kept
    return res
