"""短い切り抜き(確認用の小さい版など)が、元の録画の何秒から始まっているかを音で探す。"""
import numpy as np

from .common import load_pcm, real_path

SR = 4000


def find_start(clip, src, around, window=120.0, clip_start=0.0):
    clip, src = real_path(clip), real_path(src)
    a = load_pcm(clip, start=clip_start, dur=8.5, sr=SR, mono=True)[: SR * 8].astype(np.float64) if clip_start else \
        load_pcm(clip, sr=SR, mono=True)[: SR * 8].astype(np.float64)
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


def offset_between(cam, rec, at=60.0, window=900.0):
    """別撮りの録音 rec が、カメラ cam より何秒進んでいるか(録音の秒 = カメラの秒 + voff)。
    カメラの at 秒からの8秒の音を、録音の中から探す。2か所で測って合わなければ止める。"""
    r1 = find_start(cam, rec, at, window, clip_start=at)
    r2 = find_start(cam, rec, at * 3, window, clip_start=at * 3)
    v1, v2 = r1["start"] - at, r2["start"] - at * 3
    if abs(v1 - v2) > 0.05 or min(r1["score"], r2["score"]) < 0.3:
        from .common import EditError
        raise EditError(f"カメラと録音の位置が合いません({v1:.2f}秒／{v2:.2f}秒、一致度 {r1['score']}／{r2['score']})。同じ時の録音か確かめてください")
    return round((v1 + v2) / 2, 3)
