"""出す前の確認。通らないものは「アップ禁止」として知らせる。
- 被りチェック(ショートの型の黒い範囲に収まっているか)
- 音の照合(レッスン): BGM を引いて元の音と比べ、音量差±0.1dB以内・フェードなし
- 音の照合(ライブ): 元の音とサンプル単位で同じか
"""
import io
import json
import subprocess

import numpy as np

from . import rules
from .common import FFMPEG, load_pcm


def safe_check(video, times):
    from PIL import Image
    bad, tight = [], []
    for t in times:
        png = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{max(0, t):.2f}", "-i", video, "-frames:v", "1",
                              "-vf", "scale=1080:1920", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
        if not png:
            continue
        a = np.asarray(Image.open(io.BytesIO(png)).convert("L")).copy()
        if getattr(rules, "VIDEO_FREE", False):   # 映像は型の外に出てよい(12/18)。映像の範囲を調べない
            L = rules.LAYOUT
            vh = int(round(L["vw"] * 9 / 16))
            a[L["vy"]:L["vy"] + vh + 1, L["vx"]:L["vx"] + L["vw"]] = 0
        ys, xs = np.nonzero(a > 40)
        m = ~rules.safe_mask(xs, ys)
        cap = (ys > 907) & (ys <= 1465) & ((xs < rules.CAP_X[0]) | (xs > rules.CAP_X[1])) & ~m
        if cap.any():
            tight.append({"t": round(t, 1), "x": [int(xs[cap].min()), int(xs[cap].max())]})
        if m.any():
            bad.append({"t": round(t, 1), "px": int(m.sum()), "x": [int(xs[m].min()), int(xs[m].max())], "y": [int(ys[m].min()), int(ys[m].max())]})
    return {"pass": not bad, "bad": bad, "tight": tight}


def verify_lesson(out):
    base = out[:-4]
    J = json.load(open(base + ".audio.json"))
    SR, ch = J["sr"], J["ch"]
    y = load_pcm(out, sr=SR, ch=ch).astype(np.float64)
    src = load_pcm(J["src"], sr=SR, ch=ch).astype(np.float64)
    if J.get("xfade"):   # 話のつなぎ目のクロスフェード(12/17 認められた例外)も同じように作って比べる
        from .common import xfade_join
        R = [[r["src"][0], r["src"][1], r.get("kind", "talk")] for r in J["ranges"]]
        ref = xfade_join(src, R, SR, J["xfade"]).astype(np.float64)
    else:
        ref = np.concatenate([src[a:b] for a, b in (r["src_sample"] for r in J["ranges"])])
    SG = float(J.get("src_gain_db") or 0)
    if SG:
        ref = ref * 10 ** (SG / 20)
    try:
        bg = np.fromfile(base + ".bgm.f32", dtype=np.float32).reshape(-1, ch).astype(np.float64)
    except (FileNotFoundError, ValueError):
        bg = np.zeros_like(ref)
    m = min(len(y), len(ref), len(bg) if len(bg) else len(ref))
    if len(bg) < m:
        bg = np.zeros_like(ref)
    y, ref, bg = y[:m], ref[:m], bg[:m]
    r = y - bg
    gains, bad = [], []
    for s in range(0, max(1, m - SR), SR // 2):
        R = ref[s:s + SR]
        Y = r[s:s + SR]
        e = (R ** 2).sum()
        if e / max(1, R.size) < 1e-7:
            continue
        g = 20 * np.log10(max((Y * R).sum() / e, 1e-9))
        gains.append(g)
        if abs(g) > 0.1:
            bad.append((round(s / SR, 1), round(g, 3)))
    err = ((r - ref) ** 2).sum()
    snr = 10 * np.log10((ref ** 2).sum() / max(err, 1e-20))

    def edge(sl):
        R = ref[sl]
        Y = r[sl]
        e = (R ** 2).sum()
        return None if e / max(1, R.size) < 1e-8 else round(20 * np.log10(max((Y * R).sum() / e, 1e-9)), 3)

    n = int(0.25 * SR)
    head, tail = edge(slice(0, n)), edge(slice(m - n, m))
    ok = (not bad) and snr > 25 and all(v is None or abs(v) < 0.3 for v in (head, tail))
    return {"pass": bool(ok), "snr_db": round(float(snr), 1), "gain_db": [round(min(gains), 3), round(max(gains), 3)] if gains else None,
            "head": head, "tail": tail, "bad": bad[:10], "gain_applied_db": SG}


def verify_same(out, src, src_start, dur, gain_db=0.0):
    """ライブ: 書き出した音が元の start〜start+dur とサンプル単位で同じか(一律ゲインだけは許す)。"""
    info_sr = None
    y = load_pcm(out).astype(np.float64)
    ch = y.shape[1]
    from .common import probe
    info_sr = probe(out)["sr"]
    x = load_pcm(src, start=max(0, src_start - 0.2), dur=dur + 0.4, ch=ch).astype(np.float64)
    if gain_db:
        x = x * 10 ** (gain_db / 20)
    # 位置合わせ(±0.2秒)
    a = y[: info_sr * 3].mean(1)
    best = (0, -1e30)
    xm = x.mean(1)
    for d in range(0, int(0.4 * info_sr)):
        b = xm[d:d + len(a)]
        if len(b) < len(a):
            break
        c = float((a * b).sum())
        if c > best[1]:
            best = (d, c)
    d = best[0]
    x = x[d:d + len(y)]
    m = min(len(x), len(y))
    lo, hi = int(0.05 * info_sr), m - int(0.05 * info_sr)   # AAC の頭と終わりの1フレームは除く
    diff = float(np.abs(x[lo:hi] - y[lo:hi]).max()) if hi > lo else 1.0
    same = diff < (1e-4 if gain_db else 1e-6)
    return {"pass": bool(same and abs(len(y) / info_sr - dur) < 0.1), "max_diff": diff,
            "offset_s": round(d / info_sr - 0.2, 4), "length_s": round(len(y) / info_sr, 3)}
