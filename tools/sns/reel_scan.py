"""自分のリールの出だしと音を測る（読み取りだけ。投稿や設定は変えない）。
結果は Dropbox の非公開の場所 /sns-analysis/reels/ へ：scan.json と、出だしのコマの一覧 sheet_*.jpg。"""
import json
import os
import subprocess
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import cv2
import imageio_ffmpeg
import numpy as np

import daily_check as d

FF = imageio_ffmpeg.get_ffmpeg_exe()
SINCE = os.environ.get("SCAN_SINCE") or "2025-04-01"
AT = (0.05, 0.5, 1.0, 2.0, 3.0, 6.0)


def reels():
    ig, after, out = d.p_meta.IG_USER_ID, None, []
    for _ in range(10):
        q = dict(fields="id,timestamp,media_product_type,permalink,caption,media_url", limit=50)
        if after:
            q["after"] = after
        r = d.ig_get(f"{ig}/media", **q)
        out += [m for m in r.get("data", []) if m.get("media_product_type") == "REELS" and m["timestamp"] >= SINCE]
        after = (r.get("paging", {}).get("cursors") or {}).get("after")
        if not after or not r.get("data") or r["data"][-1]["timestamp"] < SINCE:
            break
    return out


def audio(path):
    raw = subprocess.run([FF, "-v", "error", "-i", path, "-ac", "1", "-ar", "22050", "-f", "s16le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    if len(x) < 22050:
        return {}
    hop, n = 256, 1024
    fr = np.lib.stride_tricks.sliding_window_view(x, n)[::hop] * np.hanning(n)
    S = np.log1p(100 * np.abs(np.fft.rfft(fr, axis=1)).astype(np.float32))
    flux = np.maximum(S[1:] - S[:-1], 0)[:, 90:].mean(1)   # 約2kHz以上＝シンバルやスネアの打つ音が中心
    t = np.arange(len(flux)) * hop / 22050
    thr = np.median(flux) + 1.0 * flux.std()
    pk = [i for i in range(3, len(flux) - 3) if flux[i] > thr and flux[i] == flux[i - 3:i + 4].max()]
    tp = t[pk]
    q = len(x) // 5512
    rms = np.sqrt((x[:q * 5512].reshape(q, 5512) ** 2).mean(1) + 1e-9)
    db = 20 * np.log10(rms)
    return {"rms025": [round(float(v), 1) for v in db[:240]], "onset": [round(float(v), 2) for v in tp[:600]],
            "flux05": [round(float(flux[(t >= a) & (t < a + .5)].mean()), 3) for a in np.arange(0, min(t[-1], 90) - .5, .5)]}


def video(path):
    c = cv2.VideoCapture(path)
    fps = c.get(5) or 30
    n = int(c.get(7))
    W, H = int(c.get(3)), int(c.get(4))
    want = {int(a * fps): a for a in AT}
    step = max(1, round(fps / 10))
    prev, mot, tiles, info = None, [], {}, {}
    for i in range(min(n, int(fps * 60))):
        ok = c.grab()
        if not ok:
            break
        if i not in want and i % step:
            continue
        ok, f = c.retrieve()
        if not ok:
            break
        if i in want:
            tiles[want[i]] = cv2.resize(f, (180, 320))
        if i % step == 0:
            g = cv2.cvtColor(cv2.resize(f, (90, 160)), cv2.COLOR_BGR2GRAY)
            if prev is not None:
                mot.append(float(cv2.absdiff(g, prev).mean()))
            prev = g
        if i == int(fps):
            g = cv2.cvtColor(cv2.resize(f, (360, 640)), cv2.COLOR_BGR2GRAY)
            sh = [float(cv2.Laplacian(g[a:b], cv2.CV_64F).var()) for a, b in ((0, 100), (100, 220), (220, 420), (420, 540), (540, 640))]
            info = {"sharp5": [round(v, 1) for v in sh], "bright": round(float(g.mean()), 1), "bright_mid": round(float(g[220:480].mean()), 1)}
    return {"w": W, "h": H, "fps": round(fps, 2), "sec": round(n / fps, 2), "motion10": [round(v, 2) for v in mot[:600]], **info}, tiles


def one(m):
    r = {"id": m["id"], "ts": m["timestamp"], "link": m.get("permalink"), "caption": (m.get("caption") or "")[:300]}
    if not m.get("media_url"):
        return {**r, "error": "media_urlなし"}, {}
    try:
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "a.mp4")
            with urllib.request.urlopen(m["media_url"], timeout=120) as u, open(p, "wb") as f:
                f.write(u.read())
            v, tiles = video(p)
            return {**r, **v, **audio(p)}, tiles
    except Exception as e:  # noqa: BLE001
        return {**r, "error": f"{type(e).__name__} {str(e)[:120]}"}, {}


def main():
    d.p_meta.page_token()
    ms = reels()
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, ms))
    d.media.upload(f"{d.OUT}/reels/scan.json", json.dumps([r for r, _ in res], ensure_ascii=False).encode())
    for k in range(0, len(res), 10):
        rows = []
        for j, (r, tiles) in enumerate(res[k:k + 10]):
            lab = np.zeros((320, 90, 3), np.uint8)
            cv2.putText(lab, f"#{k + j}", (4, 40), 0, .8, (255, 255, 255), 2)
            cv2.putText(lab, r["ts"][2:10], (2, 80), 0, .42, (255, 255, 255), 1)
            cv2.putText(lab, f"{r.get('sec', 0)}s", (4, 110), 0, .5, (255, 255, 255), 1)
            rows.append(np.hstack([lab] + [tiles.get(a, np.zeros((320, 180, 3), np.uint8)) for a in AT]))
        half = (len(rows) + 1) // 2
        cols = [np.vstack(rows[:half])] + ([np.vstack(rows[half:] + [np.zeros_like(rows[0])] * (2 * half - len(rows)))] if len(rows) > 1 else [])
        ok, b = cv2.imencode(".jpg", np.hstack(cols), [1, 80])
        d.media.upload(f"{d.OUT}/reels/sheet_{k // 10:02d}.jpg", b.tobytes())
    print("測った数", len(res), "失敗", sum("error" in r for r, _ in res))


if __name__ == "__main__":
    main()
