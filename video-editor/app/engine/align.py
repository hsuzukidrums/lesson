"""短い切り抜き(確認用の小さい版など)が、元の録画の何秒から始まっているかを音で探す。"""
import numpy as np

from .common import load_pcm, real_path

SR = 4000


def find_start(clip, src, around, window=120.0):
    clip, src = real_path(clip), real_path(src)
    a = load_pcm(clip, sr=SR, mono=True)[: SR * 8].astype(np.float64)
    t0 = max(0.0, around - window)
    b = load_pcm(src, start=t0, dur=2 * window + 10, sr=SR, mono=True).astype(np.float64)
    a = (a - a.mean()) / (a.std() + 1e-9)
    n = len(b) + len(a)
    N = 1 << (n - 1).bit_length()
    c = np.fft.irfft(np.fft.rfft(b, N) * np.conj(np.fft.rfft(a, N)), N)[: len(b) - len(a)]
    # 窓ごとの大きさでそろえる
    cs = np.cumsum(np.concatenate([[0], b ** 2]))
    en = np.sqrt(np.maximum(cs[len(a):len(a) + len(c)] - cs[: len(c)], 1e-9))
    score = c / en / np.sqrt(len(a))
    k = int(np.argmax(score))
    return {"start": round(t0 + k / SR, 3), "score": round(float(score[k]), 3)}
