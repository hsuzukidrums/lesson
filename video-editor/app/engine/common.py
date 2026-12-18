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
import time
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


RUNNING = {"proc": None, "cancel": False, "out": None}   # いま動いている重い作業(止めるボタン用)


class Cancelled(EditError):
    """止めるボタンで止めた。"""


def run(cmd, log=None, check=True, timeout=None):
    """外の道具(ffmpeg など)を動かす。
    - 書き出しは Mac の順番待ち(heavy)を通して1つずつ(12/16 フリーズ対策、鈴木さんOK)
    - 時間切れあり(順番待ちを含めて、書き出しは3時間、ほかは30分)。失敗・時間切れは間をあけて3回まで(アプリの決まり A3)
    - 止めるボタンが押されたら、heavy に止める合図(TERM)を送る。heavy が中の作業ごと止めて鍵も外す(B5)"""
    if log:
        log("  $ " + " ".join(str(c) for c in cmd[:12]) + (" …" if len(cmd) > 12 else ""))
    cmd = [str(c) for c in cmd]
    hv = os.path.expanduser("~/.claude-tools/heavy")
    heavy = os.path.basename(cmd[0]).startswith("ffmpeg") and any(x in cmd for x in ("libx264", "prores_ks", "hevc_videotoolbox", "h264_videotoolbox")) \
        and os.access(hv, os.X_OK)
    if heavy:
        cmd = [hv, "動画編集_書き出し"] + cmd
    tmo = timeout or (3 * 3600 if heavy else 1800)
    tries = 3 if heavy else 1
    last = None
    for k in range(tries):
        if RUNNING["cancel"]:
            raise Cancelled("止めました")
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        RUNNING["proc"] = p
        try:
            out, err = p.communicate(timeout=tmo)
        except subprocess.TimeoutExpired:
            p.terminate()
            try:
                out, err = p.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                p.kill()
                out, err = p.communicate()
            # 時間切れは同じ条件でやり直さない(点検係 12/16)。やり直すのは失敗のときだけ
            raise EditError(f"{tmo // 60}分たっても終わらないので止めました")
        finally:
            RUNNING["proc"] = None
        r = subprocess.CompletedProcess(cmd, p.returncode, out, err)
        if RUNNING["cancel"]:
            raise Cancelled("止めました")
        if r.returncode == 0 or not check:
            return r
        last = "ffmpeg が失敗しました:\n" + err.decode("utf-8", "replace")[-1500:]
        if k + 1 < tries:
            if log:
                log(f"  失敗したので少し待ってやり直します（{k + 1}回目）")
            time.sleep(10 * (k + 1))
    raise EditError(last or "失敗しました")


def cancel_current():
    p = RUNNING.get("proc")
    if p and p.poll() is None:
        try:
            p.terminate()   # heavy には TERM だけを送る(KILL は送らない。点検係 12/16)
            return True
        except OSError:
            return False
    return False


def _alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError):
        return False


def heavy_status():
    """順番待ちの様子(heavy-status の表示をそのまま)。鍵や札はアプリから消さない(heavy 自身が10秒ごとに掃除する)。"""
    hs = os.path.expanduser("~/.claude-tools/heavy-status")
    try:
        r = subprocess.run([hs], capture_output=True, text=True, timeout=20)
        return {"text": r.stdout.strip() or r.stderr.strip()}
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"text": f"見られません: {e}"}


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
    # 素材を ~/Downloads から YouTube写し_レッスン などへ移したときも見つける(12/18)
    base = os.path.basename(path)
    for d in (os.path.expanduser("~/Downloads/YouTube写し_レッスン"), os.path.expanduser("~/Downloads")):
        for form in (None, "NFD", "NFC"):
            p3 = os.path.join(d, unicodedata.normalize(form, base) if form else base)
            if os.path.exists(p3):
                return p3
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


def xfade_plan(R, src_dur=None):
    """話のカットのつなぎ目ごとのクロスフェードの計画。R=[[a,b,kind],...](元の秒)。
    戻り値は各区間の (頭をフェードするか, おしりをフェードするか, 頭に伸ばす秒, おしりに伸ばす秒)。
    つなぎ目 = 元の動画で続いていない所(話・演奏とも。12/17 鈴木さんの編集3本は演奏とのつなぎ目にも入っていた)。伸ばす余地がなければ伸ばさない(12/17)。"""
    from . import rules
    h = rules.XFADE_EXT
    n = len(R)
    plan = [[False, False, 0.0, 0.0] for _ in R]
    for i in range(n - 1):
        a0, b0, k0 = R[i][:3]
        a1, b1, k1 = R[i + 1][:3]
        if abs(a1 - b0) < 1e-3:     # 元で続いている所はつなぎ目ではない
            continue
        plan[i][1] = plan[i + 1][0] = True
        near = 0 <= a1 - b0 < 2 * h      # 切った所が短く、伸ばすと同じ音が二重になる
        if not near and (src_dur is None or b0 + h <= src_dur):
            plan[i][3] = h
        if not near and a1 - h >= 0:
            plan[i + 1][2] = h
    return plan


def xfade_join(x, R, SR, plan):
    """元の音 x(サンプル×ch) から R をつないだ音を作り、話のつなぎ目だけ S字のクロスフェードにする。長さは区間の合計と同じ。"""
    from . import rules
    import numpy as _np
    parts = []
    for a, b, *_ in R:
        k0 = int(round(a * SR)); n = int(round((b - a) * SR))
        parts.append(x[k0:k0 + n].astype(_np.float32))
    y = _np.concatenate(parts).copy()
    pos = _np.cumsum([0] + [len(p) for p in parts])
    w = int(round(rules.XFADE * SR)); hw = w // 2
    t = (_np.arange(w) + 0.5) / w
    fin = (0.5 - 0.5 * _np.cos(_np.pi * t)).astype(_np.float32)   # S字(easeInOut)
    fout = 1.0 - fin
    if x.ndim > 1:
        fin, fout = fin[:, None], fout[:, None]
    for i in range(len(R) - 1):
        if not (plan[i][1] and plan[i + 1][0]):
            continue
        J = int(pos[i + 1])
        b0 = int(round(R[i][0] * SR)) + len(parts[i])     # 前の区間の元の終わり
        a1 = int(round(R[i + 1][0] * SR))                 # 次の区間の元の始まり
        eo, ei = int(round(plan[i][3] * SR)), int(round(plan[i + 1][2] * SR))
        # 前のカット: 終わりの hw は元の音、その後ろ eo は伸ばした音。次のカット: 頭の前 ei は伸ばした音
        pa = x[b0 - hw:b0 + eo].astype(_np.float32) if b0 + eo <= len(x) else None
        pb = x[a1 - ei:a1 + hw].astype(_np.float32) if a1 - ei >= 0 else None
        if pa is None or pb is None:
            continue
        # 重ねる窓: 出力の J-hw〜J+max(eo,ei)… 長さは w に統一(伸ばせない側はフェードだけ)
        s0 = J - hw
        prev = _np.zeros_like(y[s0:s0 + w]); nxt = _np.zeros_like(prev)
        prev[:len(pa[:w])] = pa[:w]
        q = pb[-w:] if len(pb) >= w else pb
        nxt[w - len(q):] = q
        y[s0:s0 + w] = prev * fout + nxt * fin
    return y
