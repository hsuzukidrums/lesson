"""ライブの引きの画を、メンバー全員が映る範囲でなるべくアップにする(2026/12/16 鈴木さんの決まり)。

考え方: 演奏している人(手・体・楽器)は曲の間ずっと動いている。お客さんや壁はあまり動かない。
曲の中から数十コマを小さく取り出し、コマどうしの違い(動き)の中央値を場所ごとに出して、
「ずっと動いている所」をメンバーの居場所とみなす。その全部を囲む 16:9 の枠に、少し余白をつけて寄せる。
寄りすぎて画が粗くならないよう、元の幅の MIN_W より小さくはしない。
"""
import subprocess

import numpy as np

from .common import FFMPEG

AW, AH = 320, 180      # 調べるときの大きさ
MARGIN = 0.07          # 枠の外側の余白(枠の大きさに対して)
MIN_W = 0.55           # これより寄らない(元の幅に対して)
HEAD_ROOM = 0.10       # 頭の上は少し多めに残す(枠の高さに対して)


def _frames(src, start, dur, n=60):
    step = max(0.5, dur / n)
    cmd = [FFMPEG, "-v", "error", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", src,
           "-vf", f"fps=1/{step:.3f},scale={AW}:{AH}:flags=area,format=gray", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    k = len(raw) // (AW * AH)
    return np.frombuffer(raw[:k * AW * AH], np.uint8).reshape(k, AH, AW).astype(np.int16)


def _blur(m, r):
    k = np.ones(2 * r + 1) / (2 * r + 1)
    m = np.apply_along_axis(lambda v: np.convolve(v, k, "same"), 0, m)
    return np.apply_along_axis(lambda v: np.convolve(v, k, "same"), 1, m)


def find_frame(src, start, dur, aspect=16 / 9):
    """返り値: (x, y, w, h) 0〜1 の割合。寄せる枠。"""
    f = _frames(src, start, dur)
    if len(f) < 6:
        return (0.0, 0.0, 1.0, 1.0)
    d = np.abs(np.diff(f, axis=0))
    mot = np.median(d, axis=0).astype(np.float32)          # ずっと動いている所
    mot = _blur(mot, 3)
    thr = max(np.percentile(mot, 85), mot.max() * 0.25)
    m = mot > thr
    if m.sum() < 20:
        return (0.0, 0.0, 1.0, 1.0)
    # 端の小さな外れ(画面の端で動く人・照明)を除くため、動きの量の 2%〜98% を囲む
    cx = np.cumsum(m.sum(0)) / m.sum()
    cy = np.cumsum(m.sum(1)) / m.sum()
    x0, x1 = np.searchsorted(cx, 0.02) / AW, (np.searchsorted(cx, 0.98) + 1) / AW
    y0, y1 = np.searchsorted(cy, 0.02) / AH, (np.searchsorted(cy, 0.98) + 1) / AH
    w, h = x1 - x0, y1 - y0
    # 余白と頭の上
    x0 -= w * MARGIN; x1 += w * MARGIN
    y0 -= h * (MARGIN + HEAD_ROOM); y1 += h * MARGIN
    w, h = x1 - x0, y1 - y0
    # 16:9 にそろえる(元の画も 16:9 の割合で考える)
    src_aspect = 16 / 9
    rel = aspect / src_aspect            # 割合で表した幅/高さ
    if w / h < rel:
        nw = h * rel; x0 -= (nw - w) / 2; w = nw
    else:
        nh = w / rel; y0 -= (nh - h) / 2; h = nh
    if w < MIN_W:
        s = MIN_W / w; cxm, cym = x0 + w / 2, y0 + h / 2
        w, h = w * s, h * s; x0, y0 = cxm - w / 2, cym - h / 2
    if w > 1 or h > 1:
        return (0.0, 0.0, 1.0, 1.0)
    x0 = min(max(0.0, x0), 1 - w)
    y0 = min(max(0.0, y0), 1 - h)
    return (round(x0, 4), round(y0, 4), round(w, 4), round(h, 4))


def crop_filter(box, W, H, outW=None, outH=None):
    x, y, w, h = box
    cw, ch = int(W * w) // 2 * 2, int(H * h) // 2 * 2
    return f"crop={cw}:{ch}:{int(W * x)}:{int(H * y)},scale={outW or W}:{outH or H}:flags=lanczos"
