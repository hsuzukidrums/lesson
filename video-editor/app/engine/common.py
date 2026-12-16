"""共通の道具: ffmpeg の場所、素材の情報、音の読み込み、音量の測定。

音のルール(絶対): 音質・音色は元の素材から一切変えない。
ここにある関数は「読む・測る」だけで、音を加工する関数は置かない。
例外の「全体を一律に上げる」は rules.uniform_gain_db() で量を決め、各編集で掛け算1回だけ行う。
"""
import json
import os
import re
import shutil
import subprocess
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
ASSETS = os.path.join(APP, "assets")
FONTS = os.path.join(ASSETS, "fonts")
BGM_DEFAULT = os.path.join(ASSETS, "bgm", "bgm_cooking.wav")


def _find(name):
    for d in (os.environ.get("VE_BIN", ""), os.path.join(APP, "..", "bin"),
              "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
        p = os.path.join(d, name)
        if d and os.path.isfile(p) and os.access(p, os.X_OK):
            return os.path.abspath(p)
    return shutil.which(name) or name


FFMPEG = _find("ffmpeg")
FFPROBE = _find("ffprobe")


class EditError(Exception):
    """鈴木さんに見せる言葉で書いたエラー。"""


def run(cmd, log=None, check=True):
    if log:
        log("  $ " + " ".join(str(c) for c in cmd[:12]) + (" …" if len(cmd) > 12 else ""))
    cmd = [str(c) for c in cmd]
    # 書き出し(映像の作り直し)は Mac の順番待ちを通して1つずつ動かす(12/16 フリーズ対策、鈴木さんOK)
    hv = os.path.expanduser("~/.claude-tools/heavy")
    if os.path.basename(cmd[0]).startswith("ffmpeg") and any(x in cmd for x in ("libx264", "prores_ks", "hevc_videotoolbox", "h264_videotoolbox")) \
            and os.access(hv, os.X_OK):
        heavy_clean()
        cmd = [hv, "動画編集_書き出し"] + cmd
    r = subprocess.run(cmd, capture_output=True)
    if check and r.returncode != 0:
        raise EditError("ffmpeg が失敗しました:\n" + r.stderr.decode("utf-8", "replace")[-1500:])
    return r


def _alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError):
        return False


def heavy_clean():
    """順番待ちに残った「もう動いていない作業」の札を片付ける。
    (12/16 声づくりが途中で止まった後、その札が先頭に残り、書き出しが永遠に待たされた)"""
    q, lk = "/tmp/heavy.queue", "/tmp/heavy.lock"
    gone = []
    try:
        for n in os.listdir(q):
            parts = n.split("_", 2)
            if len(parts) >= 2 and not _alive(parts[1]):
                try:
                    os.remove(os.path.join(q, n))
                    gone.append(n)
                except OSError:
                    pass
    except OSError:
        pass
    try:
        pid = open(os.path.join(lk, "pid")).read().strip()
        if pid and not _alive(pid):
            shutil.rmtree(lk, ignore_errors=True)
            gone.append("lock")
    except OSError:
        pass
    return gone


def heavy_status():
    q, lk = "/tmp/heavy.queue", "/tmp/heavy.lock"
    st = {"queue": [], "lock": None}
    try:
        st["queue"] = sorted(os.listdir(q))
    except OSError:
        pass
    try:
        st["lock"] = {"pid": open(os.path.join(lk, "pid")).read().strip(), "name": open(os.path.join(lk, "name")).read().strip()}
    except OSError:
        pass
    return st


def has_libass():
    try:
        r = subprocess.run([FFMPEG, "-hide_banner", "-filters"], capture_output=True, text=True)
        return re.search(r"^\s*\S+\s+ass\s", r.stdout, re.M) is not None
    except OSError:
        return False


def real_path(path):
    """外付けHDD(exFAT など)では、濁点などの文字の形(NFC/NFD)が違うと見つからないことがある。両方ためす。"""
    import unicodedata
    if os.path.exists(path):
        return path
    for form in ("NFD", "NFC"):
        p2 = unicodedata.normalize(form, path)
        if os.path.exists(p2):
            return p2
    return path


def probe(path):
    path = real_path(path)
    if not os.path.isfile(path):
        raise EditError(f"ファイルが見つかりません: {path}")
    r = subprocess.run([FFPROBE, "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise EditError(f"動画として読めません: {path}")
    j = json.loads(r.stdout)
    info = {"path": path, "duration": float(j["format"].get("duration", 0) or 0)}
    for s in j["streams"]:
        if s["codec_type"] == "video" and "width" not in info:
            fr = s.get("avg_frame_rate") or s.get("r_frame_rate") or "30/1"
            n, d = (fr.split("/") + ["1"])[:2]
            fps = float(n) / float(d) if float(d) else 30.0
            if fps <= 0 or fps > 240:
                n, d = s.get("r_frame_rate", "30/1").split("/")
                fps = float(n) / float(d)
            rot = 0
            for sd in s.get("side_data_list", []) or []:
                if "rotation" in sd:
                    rot = int(sd["rotation"])
            if "rotate" in (s.get("tags") or {}):
                rot = int(s["tags"]["rotate"])
            w, h = int(s["width"]), int(s["height"])
            if abs(rot) in (90, 270):
                w, h = h, w
            info.update(width=w, height=h, fps=fps, fps_str=s.get("r_frame_rate", "30/1"),
                        vcodec=s.get("codec_name"), rotation=rot)
        if s["codec_type"] == "audio" and "sr" not in info:
            info.update(sr=int(s["sample_rate"]), ch=int(s.get("channels", 2)), acodec=s.get("codec_name"))
    if "sr" not in info:
        raise EditError("この動画には音が入っていません。")
    return info


def load_pcm(path, start=None, dur=None, sr=None, ch=None, mono=False):
    """元の音をそのまま float32 で読む(サンプル単位の照合にも使う)。"""
    cmd = [FFMPEG, "-v", "error"]
    if start is not None:
        cmd += ["-ss", f"{max(0, start):.6f}"]
    cmd += ["-i", path]
    if dur is not None:
        cmd += ["-t", f"{dur:.6f}"]
    cmd += ["-map", "0:a:0", "-vn"]
    if mono:
        cmd += ["-ac", "1"]
    elif ch:
        cmd += ["-ac", str(ch)]
    if sr:
        cmd += ["-ar", str(sr)]
    cmd += ["-f", "f32le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise EditError("音を読めません: " + r.stderr.decode("utf-8", "replace")[-500:])
    x = np.frombuffer(r.stdout, np.float32)
    if mono:
        return x
    c = ch or probe(path)["ch"]
    return x[: len(x) // c * c].reshape(-1, c)


def frames_db(x, sr, hop=0.01):
    """10ms ごとの音の大きさ(dBFS)。"""
    if x.ndim == 2:
        x = x.mean(1)
    F = max(1, int(hop * sr))
    n = len(x) // F
    if n == 0:
        return np.zeros(0)
    return 10 * np.log10((x[: n * F].reshape(n, F).astype(np.float64) ** 2).mean(1) + 1e-12)


def loudness(x, sr):
    """ラウドネス(LUFS)とトゥルーピーク(dBFS)を測る。測るだけで音は変えない。"""
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "m.f32")
        np.ascontiguousarray(x, np.float32).tofile(p)
        ch = 1 if x.ndim == 1 else x.shape[1]
        r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "-i", p,
                            "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True)
    txt = r.stderr
    I = re.findall(r"I:\s+(-?[\d.]+|-inf) LUFS", txt)
    P = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", txt)
    i = float(I[-1]) if I and I[-1] != "-inf" else -70.0
    tp = float(P[-1]) if P and P[-1] != "-inf" else -70.0
    return i, tp


def ts(t):
    t = max(0.0, t)
    return f"{int(t // 60)}:{t % 60:05.2f}"


def out_dir():
    d = os.environ.get("VE_OUT") or os.path.expanduser("~/Movies/動画編集_書き出し")
    os.makedirs(d, exist_ok=True)
    return d


def safe_name(s):
    s = re.sub(r'[\\/:*?"<>|\n]+', "_", s).strip() or "動画"
    return s[:80]
