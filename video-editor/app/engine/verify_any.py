"""アプリの外で作った動画も含めて、出す前の確認を行う。
- 被りチェック：ショート（縦長）の文字が、ショートの型の見える範囲（黒い所）に収まっているか
- 音の照合：仕上がりの音が、元の動画の音と「音量以外は同じ」か（つなぎ目のずれ、フェード、圧縮などがないか）
"""
import os
import subprocess
import tempfile
import shutil

import numpy as np

from . import rules
from .common import FFMPEG, EditError, load_pcm, probe

HERE = os.path.dirname(os.path.abspath(__file__))


def ocr_bin():
    for p in (os.path.join(HERE, "..", "..", "bin", "ocr"), os.path.expanduser("~/Downloads/dub_sample/telop/ocr")):
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return os.path.abspath(p)
    return None


# ---------- 被りチェック ----------
def _template(img):
    """型を重ねる：見えない所（白・灰色の所）を半透明の赤で示す"""
    from PIL import Image
    W, H = 1080, 1920
    ys, xs = np.mgrid[0:H, 0:W]
    ok = rules.safe_mask(xs, ys)
    a = np.asarray(img.convert("RGB").resize((W, H))).astype(np.float32)
    a[~ok] = a[~ok] * 0.45 + np.array([230, 40, 40]) * 0.55
    return Image.fromarray(a.astype(np.uint8))


def safe_any(video, out_png, every=1.0, log=print, progress=None):
    from PIL import Image, ImageDraw
    r = subprocess.run([FFMPEG, "-i", video], capture_output=True, text=True).stderr
    import re
    m = re.search(r"Video:.*?(\d{3,5})x(\d{3,5})", r); d = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r)
    if not m or not d:
        raise EditError("動画を読めませんでした")
    w, h = int(m[1]), int(m[2])
    rot = re.search(r"rotat\w*\s*:\s*(-?\d+)", r)
    if rot and abs(int(rot[1])) % 180 == 90:
        w, h = h, w
    info = {"duration": int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3])}
    if h <= w:
        raise EditError("縦長の動画ではありません（ショートの被りチェックは縦長の動画用です）")
    dur = info["duration"]
    n = min(90, max(1, int(dur / every)))
    times = [i * dur / n for i in range(n)]
    tmp = tempfile.mkdtemp(prefix="ve_safe_")
    ocr = ocr_bin()
    bad = []
    try:
        files = []
        for i, t in enumerate(times):
            p = os.path.join(tmp, f"{i + 1:05d}.png")
            subprocess.run([FFMPEG, "-v", "error", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1", "-vf", "scale=1080:1920", p])
            if os.path.exists(p):
                files.append((t, p))
            if progress:
                progress(0.5 * (i + 1) / n)
        boxes = {}
        if ocr:
            log("文字を読み取っています")
            r = subprocess.run([ocr] + [p for _, p in files], capture_output=True, text=True)
            for ln in r.stdout.splitlines():
                c = ln.split("\t")
                if len(c) < 3:
                    continue
                x, y, bw, bh = (float(z) for z in c[1].split())
                boxes.setdefault(c[0], []).append((x * 1080, y * 1920, bw * 1080, bh * 1920, c[2]))
        else:
            log("文字の読み取りが使えないので、型を重ねた画像だけ作ります")
        for t, p in files:
            for x, y, bw, bh, s in boxes.get(p, []):
                xs = np.array([x, x + bw, x, x + bw]); ys = np.array([y, y, y + bh, y + bh])
                if not rules.safe_mask(xs, ys).all():
                    bad.append({"t": round(t, 1), "text": s, "box": [int(x), int(y), int(bw), int(bh)]})
        if progress:
            progress(0.85)
        # 見比べ用の画像：はみ出しがあればそのコマ、なければ均等に6コマ
        pick = sorted({b["t"] for b in bad})[:6] or [times[int(i * (len(times) - 1) / 5)] for i in range(min(6, len(times)))]
        thumbs = []
        for t in pick:
            tp = min(files, key=lambda f: abs(f[0] - t))
            im = _template(Image.open(tp[1]))
            d = ImageDraw.Draw(im)
            for x, y, bw, bh, s in boxes.get(tp[1], []):
                xs = np.array([x, x + bw, x, x + bw]); ys = np.array([y, y, y + bh, y + bh])
                okb = rules.safe_mask(xs, ys).all()
                d.rectangle([x, y, x + bw, y + bh], outline=(40, 200, 80) if okb else (255, 230, 0), width=6)
            thumbs.append(im.resize((360, 640)))
        sheet = Image.new("RGB", (360 * len(thumbs), 640), "white")
        for i, im in enumerate(thumbs):
            sheet.paste(im, (i * 360, 0))
        os.makedirs(os.path.dirname(out_png), exist_ok=True)
        sheet.save(out_png)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"pass": not bad, "bad": bad[:30], "sheet": out_png, "ocr": bool(ocr), "checked": len(files)}


# ---------- 音の照合 ----------
SR = 8000


def _xcorr(a, b):
    """b の中で a がいちばん合う位置"""
    n = 1 << int(np.ceil(np.log2(len(a) + len(b))))
    c = np.fft.irfft(np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n)), n)[: len(b) - len(a) + 1]
    # 正規化（b の区間の大きさで割る）
    e = np.sqrt(np.convolve(b ** 2, np.ones(len(a)), "valid")) + 1e-9
    c = c / e / (np.sqrt((a ** 2).sum()) + 1e-9)
    i = int(np.argmax(c))
    return i, float(c[i])


def audio_any(src, out, log=print, progress=None):
    x = load_pcm(src, sr=SR, mono=True).astype(np.float64).ravel()
    y = load_pcm(out, sr=SR, mono=True).astype(np.float64).ravel()
    if len(y) < SR:
        raise EditError("仕上がりの音が短すぎます")
    blk = 2 * SR
    res = []
    last = None
    nb = len(y) // blk
    for k in range(nb):
        a = y[k * blk:(k + 1) * blk]
        if (a ** 2).mean() < 1e-7:
            continue
        found = None
        if last is not None:  # 前の続きの近くから探す（ジェットカットでも近い所にあることが多い）
            lo = max(0, last + blk - 3 * SR); hi = min(len(x), last + blk + 6 * SR)
            if hi - lo > blk:
                i, c = _xcorr(a, x[lo:hi])
                if c > 0.9:
                    found = (lo + i, c)
        if found is None:
            i, c = _xcorr(a, x)
            found = (i, c)
        pos, c = found
        r = x[pos:pos + blk]
        g = (a * r).sum() / max((r * r).sum(), 1e-12)
        err = a - g * r
        snr = 10 * np.log10((a * a).sum() / max((err * err).sum(), 1e-20))
        res.append({"t": round(k * 2.0, 1), "src_t": round(pos / SR, 2), "corr": round(c, 4),
                    "gain_db": round(20 * np.log10(max(abs(g), 1e-9)), 2), "snr_db": round(snr, 1)})
        last = pos
        if progress:
            progress((k + 1) / nb)
    if not res:
        raise EditError("仕上がりに音がありません")
    same = [r for r in res if r["corr"] > 0.97]
    other = [r for r in res if r["corr"] <= 0.97]
    gains = [r["gain_db"] for r in same]
    med = float(np.median(gains)) if gains else None
    off = [r for r in same if abs(r["gain_db"] - med) > 0.5]
    ok = bool(same) and not off and len(other) <= max(1, 0.05 * len(res))
    return {"pass": ok, "gain_db": round(med, 2) if med is not None else None,
            "blocks": len(res), "matched": len(same),
            "gain_changes": off[:20],      # 途中で音量が変わっている所（フェード・圧縮など）
            "not_in_source": other[:20],   # 元にない音（BGM・効果音・吹き替えなど）が入っている所
            "snr_db_median": round(float(np.median([r["snr_db"] for r in same])), 1) if same else None}
