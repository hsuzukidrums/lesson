"""中国語吹き替え（ビリビリ用）。

ビリビリ担当の手順（~/Downloads/dub_sample/bilibili/手順.md）をそのまま動かす。
訳（work/cn_lines.txt）と画面の文字の指定（*_fc.txt と .ass）は Claude が作り、
ここでは 声の分離 → 置く位置 → 声づくり（Chatterbox）→ 合成 → 字幕と文字の焼き込み → 確認 を行う。
長くかかる（24分の動画で約2時間）ので、アプリを閉じても止まらないよう別に動かす。
"""
import glob
import json
import os
import re
import subprocess
import time

from .common import EditError

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "dub_scripts")
DS = os.environ.get("DUB_SAMPLE", os.path.expanduser("~/Downloads/dub_sample"))
BASE = os.path.join(DS, "bilibili")


def _rows(p):
    try:
        with open(p, encoding="utf-8") as f:
            return sum(1 for l in f if l.strip())
    except OSError:
        return 0


def find_video(d):
    vs = sorted(glob.glob(os.path.join(d, "src", "*.mp4")))
    return vs[0] if vs else None


def find_telop(d):
    for c in (os.path.join(d, "telop"), os.path.join(d, "work", "telop")):
        if glob.glob(os.path.join(c, "*_fc.txt")):
            return c
    return None


PROCS = {}


def _running(o):
    pr = PROCS.get(o)
    if pr is not None:
        return pr.pid if pr.poll() is None else None  # 終わった子は片付ける
    p = os.path.join(o, "app_pid.txt")
    try:
        pid = int(open(p).read().strip())
        os.kill(pid, 0)
        r = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
        return pid if r.stdout.strip() and not r.stdout.strip().startswith("Z") else None
    except (OSError, ValueError):
        return None


def status(d, out=None):
    d = d.rstrip("/")
    o = (out or d).rstrip("/")
    w = os.path.join(d, "work")
    nj, nc = _rows(os.path.join(w, "ja.tsv")), _rows(os.path.join(w, "cn_lines.txt"))
    ns = _rows(os.path.join(w, "script.tsv")) or nc
    gen = len([f for f in os.listdir(os.path.join(w, "gen")) if re.match(r"l\d+\.wav$", f)]) if os.path.isdir(os.path.join(w, "gen")) else 0
    steps = []
    try:
        steps = [l.rstrip("\n").split("\t", 1) for l in open(os.path.join(o, "app_status.txt"), encoding="utf-8") if l.strip()]
    except OSError:
        pass
    check = None
    try:
        check = json.load(open(os.path.join(o, "app_check.json"), encoding="utf-8"))
    except (OSError, ValueError):
        pass
    final = os.path.join(o, "cn_dub_sub.mp4")
    return {
        "dir": d, "out": o, "name": os.path.basename(d),
        "video": find_video(d), "telop": find_telop(d),
        "ja": nj, "cn": nc, "lines": ns, "gen": gen,
        "separated": os.path.exists(os.path.join(w, "sep", "no_vocals.npy")),
        "running": bool(_running(o)), "steps": steps,
        "last": steps[-1][1] if steps else "",
        "final": final if os.path.exists(final) else None,
        "title": (open(os.path.join(d, "title_cn.txt"), encoding="utf-8").read().strip() if os.path.exists(os.path.join(d, "title_cn.txt")) else ""),
        "thumb": os.path.join(d, "cn_thumb.jpg") if os.path.exists(os.path.join(d, "cn_thumb.jpg")) else None,
        "check": check,
    }


def folders():
    if not os.path.isdir(BASE):
        return []
    out = []
    for d in sorted(glob.glob(os.path.join(BASE, "2*_*"))):
        if os.path.isdir(os.path.join(d, "work")):
            out.append(status(d))
    return out


def start(d, telop=None, out=None, video=None):
    d = d.rstrip("/")
    o = (out or d).rstrip("/")
    v = video or find_video(d)
    if not v or not os.path.exists(v):
        raise EditError("元動画（src/〜.mp4）が見つかりません")
    from . import jagate
    try:
        jagate.check(v, d, o)
    except ValueError as e:
        raise EditError(str(e))
    st = status(d, o)
    if st["running"]:
        raise EditError("この動画はもう作っている途中です")
    if not st["ja"]:
        raise EditError("日本語の字幕（ja.tsv）がありません")
    if st["cn"] and st["cn"] != st["ja"]:  # 訳がまだないときは run.sh が MacのAIで作る
        raise EditError("訳（cn_lines.txt）の行数が日本語と合いません")
    tl = telop if telop is not None else (find_telop(d) or "-")
    os.makedirs(o, exist_ok=True)
    # アプリ（動画編集）の子として動かす：ダウンロードフォルダの許可がアプリに付いているため
    log = open(os.path.join(o, "app_dub.log"), "a")
    cmd = ["/usr/bin/nohup", "/usr/bin/caffeinate", "-dimsu", "/bin/zsh", os.path.join(SCRIPTS, "run.sh"), d, v, tl or "-", o]
    p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True, cwd=o)
    PROCS[o] = p
    open(os.path.join(o, "app_pid.txt"), "w").write(str(p.pid))
    time.sleep(0.5)
    return status(d, o)


def stop(d, out=None):
    """作っている途中の吹き替えを止める(訳を直して作り直すときなど)。できている声は残る。"""
    import signal
    d = d.rstrip("/")
    o = (out or d).rstrip("/")
    pid = _running(o)
    if not pid:
        return {"stopped": False, "note": "動いていません"}
    try:
        os.killpg(pid, signal.SIGTERM)
    except OSError:
        os.kill(pid, signal.SIGTERM)
    for _ in range(20):
        time.sleep(0.5)
        if not _running(o):
            break
    PROCS.pop(o, None)
    with open(os.path.join(o, "app_status.txt"), "a") as f:
        f.write(time.strftime("%H:%M:%S") + "\t止めました（作り直しのため）\n")
    return {"stopped": True, "pid": pid}


def telop_scan(d, video=None):
    """画面の文字の一覧だけを作り直す（読み取り済みなら、まとめ方だけ）。別に動かすのでアプリを閉じても止まらない"""
    d = d.rstrip("/")
    v = video or find_video(d)
    if not v:
        raise EditError("元動画（src/〜.mp4）が見つかりません")
    py = os.path.expanduser("~/Library/Application Support/動画編集/venv/bin/python")
    ff = os.path.join(DS, "bin", "ffmpeg")
    if not os.path.exists(ff):
        ff = os.path.join(HERE, "..", "..", "bin", "ffmpeg")
    ocr = os.path.join(HERE, "..", "..", "bin", "ocr")
    log = open(os.path.join(d, "telop.log"), "a")
    p = subprocess.Popen(["/usr/bin/nohup", "/usr/bin/caffeinate", "-dimsu", py, os.path.join(SCRIPTS, "telop_auto.py"), "scan", v, d, ff, ocr],
                         stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True, cwd=d)
    PROCS[d + "#telop"] = p
    return {"started": True, "pid": p.pid}
