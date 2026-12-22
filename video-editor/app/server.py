#!/usr/bin/env python3
"""動画編集アプリの本体。Mac の中だけで動く小さなサーバーで、画面はブラウザに出す(外には一切つながない)。
起動: python3 server.py  → http://127.0.0.1:8765
"""
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from engine import dub  # noqa: E402
from engine import verify_any  # noqa: E402
from engine import captions, jetcut, lesson_long, lesson_short, live, rules  # noqa: E402
from engine import fcpxml as fx  # noqa: E402
from engine import transcribe as tr  # noqa: E402
from engine.common import BGM_DEFAULT, EditError, has_libass, out_dir, probe, safe_name  # noqa: E402

PORT = int(os.environ.get("VE_PORT", "8765"))
JOBS = {}
LOCK = threading.Lock()   # 重い仕事は1つずつ


LOGF = os.path.expanduser("~/Library/Logs/動画編集/作業.log")


def _filelog(line):
    """作業の記録をファイルにも残す(アプリの決まり E1)。5MBを超えたら1つ前の版に回す。"""
    try:
        os.makedirs(os.path.dirname(LOGF), exist_ok=True)
        if os.path.exists(LOGF) and os.path.getsize(LOGF) > 5_000_000:
            os.replace(LOGF, LOGF + ".1")
        with open(LOGF, "a") as f:
            f.write(time.strftime("%m/%d %H:%M:%S ") + str(line).replace("\n", " / ") + "\n")
    except OSError:
        pass


QFILE = os.path.expanduser("~/Library/Application Support/動画編集/待ち.json")
QLOCK = threading.Lock()
RESUMABLE = {}   # 名前 → 仕事。アプリを入れ直しても続きから(アプリの決まり A1)


def _qsave(jid, entry):
    with QLOCK:
        try:
            Q = json.load(open(QFILE))
        except (OSError, ValueError):
            Q = {}
        if entry is None:
            Q.pop(jid, None)
        else:
            Q[jid] = entry
        os.makedirs(os.path.dirname(QFILE), exist_ok=True)
        tmp = QFILE + ".tmp"
        json.dump(Q, open(tmp, "w"), ensure_ascii=False)
        os.replace(tmp, QFILE)


def resume_queue():
    """前回の終わらなかった書き出しを、同じ順番でもう一度並べる。"""
    try:
        Q = json.load(open(QFILE))
    except (OSError, ValueError):
        return []
    again = []
    for old_id, e in sorted(Q.items(), key=lambda kv: kv[1].get("t", 0)):
        _qsave(old_id, None)
        if e.get("out"):   # 入れ直しで途中になった1本の作りかけを消してから並べ直す
            remove_partial_of(e["out"])
        fn = RESUMABLE.get(e.get("fn"))
        if fn:
            again.append(new_job(fn, *e.get("a", []), _resumed=old_id))
    return again


def new_job(fn, *a, _resumed=None, **k):
    jid = uuid.uuid4().hex[:10]
    J = {"id": jid, "state": "待ち", "log": [], "progress": 0.0, "result": None, "error": None, "t0": time.time(), "cancel": False}
    JOBS[jid] = J
    if fn.__name__ in RESUMABLE:
        _qsave(jid, {"fn": fn.__name__, "a": list(a), "t": time.time()})

    def log(s):
        J["log"].append(str(s))
        _filelog(f"{jid} {s}")

    def prog(p):
        J["progress"] = float(p)

    if fn is job_transcribe:
        k["job"] = J
    if _resumed:
        log(f"アプリを入れ直す前の続きです（前の番号 {_resumed}）")

    def work():
        from engine import common as _c
        with LOCK:
            if J["cancel"]:
                J["state"] = "止めた"
                _qsave(jid, None)
                return
            _c.RUNNING["cancel"] = False
            _c.RUNNING["out"] = None
            _c.RUNNING["jid"] = jid
            J["state"] = "作業中"
            J["started"] = time.time()
            try:
                # 空き容量が足りないときは始めない(アプリの決まり C5)
                free = shutil.disk_usage(out_dir()).free / 1e9
                if free < 5:
                    raise EditError(f"Macの空きが {free:.1f}GB しかありません。5GB以上空けてから、もう一度押してください")
                J["result"] = fn(*a, log=log, progress=prog, **k)
                J["state"] = "完了"
                J["progress"] = 1.0
            except _c.Cancelled:
                J["state"] = "止めた"
                n = remove_partial_of(_c.RUNNING.get("out"))
                log(f"止めるボタンで止めました（作りかけ {n}個を消しました）")
            except EditError as e:
                J["error"] = str(e)
                J["state"] = "失敗"
                _filelog(f"{jid} 失敗: {e}")
            except Exception as e:  # 想定外
                J["error"] = f"想定外のエラー: {e}\n" + traceback.format_exc()[-1500:]
                J["state"] = "失敗"
                _filelog(f"{jid} 失敗: {e}")
            finally:
                _c.RUNNING["cancel"] = False
                _qsave(jid, None)
    threading.Thread(target=work, daemon=True).start()
    return jid


def note_out(out):
    """いま書き出している1本の名前を覚える(止めたとき・入れ直したときに、その1本の作りかけだけを消すため)。"""
    from engine import common as _c
    _c.RUNNING["out"] = out
    jid = _c.RUNNING.get("jid")
    if jid:
        with QLOCK:
            try:
                Q = json.load(open(QFILE))
            except (OSError, ValueError):
                Q = {}
            if jid in Q:
                Q[jid]["out"] = out
                tmp = QFILE + ".tmp"
                json.dump(Q, open(tmp, "w"), ensure_ascii=False)
                os.replace(tmp, QFILE)


def remove_partial_of(out):
    """その1本の作りかけ(同じ名前で始まるファイル)だけを消す。"""
    if not out:
        return 0
    n = 0
    d, stem = os.path.dirname(out), os.path.splitext(os.path.basename(out))[0]
    for dd in (d, os.path.join(d, "確認")):
        if not os.path.isdir(dd):
            continue
        for name in os.listdir(dd):
            if name.startswith(stem):
                try:
                    os.remove(os.path.join(dd, name))
                    n += 1
                except OSError:
                    pass
    return n


def cancel(jid=None):
    """jid を止める。jid なしなら全部止める(待ち中も)。いま動いている1本は heavy に TERM を送って止める(B5)。"""
    from engine import common as _c
    hit = []
    for i, J in list(JOBS.items()):
        if jid and i != jid:
            continue
        if J["state"] == "待ち":
            J["cancel"] = True
            J["state"] = "止めた"
            _qsave(i, None)
            hit.append(i)
        elif J["state"] == "作業中":
            J["cancel"] = True
            _c.RUNNING["cancel"] = True
            _c.cancel_current()
            hit.append(i)
    return hit


# ---------- 仕事 ----------

def job_transcribe(path, log, progress, job=None):
    return tr.transcribe(path, log=log, progress=progress, partial=lambda r: job.__setitem__("partial", r))


def _stamp():
    return datetime.now().strftime("%m%d_%H%M")


def job_lesson_short(req, log, progress):
    src = req["src"]
    info = probe(src)
    title = (req.get("title1", "") + "_" + req.get("title2", "")).strip("_")
    od = os.path.join(out_dir(), "レッスンショート")
    out = os.path.join(od, f"{_stamp()}_{safe_name(title or os.path.basename(src))}.mov")
    note_out(out)
    if req.get("ranges"):   # 字幕を直して作り直すとき: 区間はそのまま
        R = req["ranges"]
        caps = req["caps"]
    else:
        words = []
        try:
            words = tr.transcribe(src, log=log, progress=lambda p: progress(p * 0.5))["words"]
        except EditError as e:
            log(str(e) + "（字幕なしで続けます）")
        log("ジェットカットの位置を決めています")
        jet_warn = []

        def jlog(m):
            log(m)
            if "注意" in m:
                jet_warn.append(m.strip())
        R = jetcut.plan_ranges(src, req["parts"], words, req.get("strength", "ふつう"), rules.FPS_SHORT,
                               req.get("fillers", True), log=jlog)
        if req.get("caps_src"):   # 人が直した字幕(元動画の秒)をそのまま使う。聞き取りからは作らない
            # 字幕の出る時刻は、実際に声が出た時刻に合わせてから移す(12/16 位置が合っていなかった)
            caps = captions.from_source(R, captions.snap_starts(req["caps_src"], words))
        else:
            caps = captions.build(R, words)
    progress(0.1)
    S = {"vsrc": src, "voff": 0, "asrc": src, "ranges": R, "caps": [{"t": c["t"], "e": c["e"], "text": c["text"]} for c in caps],
         "title1": req.get("title1", ""), "title2": req.get("title2", ""), "promo": rules.PROMO_TEXT,
         "promo_tail": float(req.get("promo_tail") or rules.PROMO_TAIL), "bgm": BGM_DEFAULT if req.get("bgm", True) and os.path.exists(BGM_DEFAULT) else None,
         "bgm_db": float(req.get("bgm_db", rules.BGM_DB)), "out": out}
    if not req.get("ranges"):
        S["jet_warn"] = jet_warn
    if req.get("promo_at") not in (None, ""):
        S["promo_at"] = float(req["promo_at"])
    if req.get("bgm_always"):
        S["bgm_always"] = True
    if req.get("bgm_off") is not None:
        S["bgm_off"] = req["bgm_off"]
    if req.get("src_gain_db") not in (None, ""):
        S["src_gain_db"] = float(req["src_gain_db"])
    rep, S2, caps2, tail = lesson_short.render(S, log=log, progress=lambda p: progress(0.1 + p * 0.8))
    log("Final Cut 用を書き出しています")
    fp = fx.export_short(S2, caps2, tail, out[:-4] + "_FinalCut用.fcpxml")
    rep["fcpxml"] = fp
    rep["ranges"] = R
    rep["caps_from"] = "fixed" if (req.get("ranges") or req.get("caps_src")) else "auto"
    rep["caps"] = [{"t": t, "e": e, "text": x} for t, e, x in caps2]
    # 書き出したあと、仕上がりの音を聞き取って字幕の時刻が声と0.3秒以内か確かめる(12/16)
    try:
        log("仕上がりの音を聞き取って、字幕と声の時刻を照らしています")
        ow = tr.transcribe(rep.get("out") or out, log=log)["words"]
        rep["cap_sync"] = captions.sync_check(caps2, ow)
        if rep["cap_sync"]:
            rep["ok"] = False
            log(f"  ✕ 声とずれている字幕 {len(rep['cap_sync'])}枚: " + "／".join(f"{b['text']}({b['at']}→{b['voice']})" for b in rep["cap_sync"][:4]))
        else:
            log("  ✓ 字幕の時刻は全部、声と0.3秒以内です")
        # 字幕の抜け: 声があるのに字幕が出ていない所(12/20)
        from engine.common import probe as _probe
        _d = float(_probe(rep.get("out") or out).get("duration") or 0)
        rep["cap_gaps"] = captions.gap_check(caps2, ow, _d, tail or 0.0)
        if rep["cap_gaps"]:
            log(f"  △ 字幕が出ていない声 {len(rep['cap_gaps'])}か所: " + "／".join(f"{g['t']}〜{g['e']}秒「{g['text']}」" for g in rep["cap_gaps"][:4]))
    except Exception as e:
        rep["cap_sync_error"] = str(e)
    rep["src_info"] = {"w": info["width"], "h": info["height"]}
    # 確認用は mp4(H.264+AAC)。仕上がりの .mov(音は元のまま)とは別に作る(アプリの決まり C4)
    try:
        from engine.common import FFMPEG, run as _run
        mo = rep.get("out") or out
        pv = os.path.splitext(mo)[0] + "_確認用.mp4"
        _run([FFMPEG, "-y", "-v", "error", "-i", mo, "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "320k",
              "-movflags", "+faststart", pv])
        rep["preview"] = pv
    except Exception as e:
        rep["preview_error"] = str(e)
    _autocheck(rep, "lesson", log)
    return rep


def job_autocheck(req, log, progress):
    out = req["out"]
    kind = req.get("kind") or ("live" if "ライブ" in out else "lesson")
    base = os.path.splitext(out)[0]
    rep = {"out": out, "audio_check": {"pass": True}, "preview": req.get("preview") or (out if out.endswith(".mp4") else base + "_確認用.mp4")}
    if os.path.exists(base + ".report.json"):
        R = json.load(open(base + ".report.json"))
        rep["audio_check"] = R.get("audio_check") or rep["audio_check"]
    if os.path.exists(base + ".caps.json"):
        rep["caps"] = [{"t": c[0], "e": c[1], "text": c[2]} for c in json.load(open(base + ".caps.json"))]
    if kind == "live":
        rep["still"] = req.get("still") or "あり"
        rep["layout"] = req.get("layout", "fit")
        if "audio_pass" in req:
            rep["audio_check"] = {"pass": bool(req["audio_pass"])}
    rep["cap_sync"] = req.get("cap_sync") or []
    _autocheck(rep, kind, log)
    return rep


def _autocheck(rep, kind, log):
    """書き出したあとの自動点検。合格は「確認待ち」、不合格は「要直し」フォルダへ(12/16)。"""
    from engine import autocheck
    try:
        log("自動点検をしています")
        res = autocheck.run(rep, kind, out_dir())
        rep["autocheck"] = res
        log("  " + autocheck.summary_text(res) + (f" → {os.path.basename(os.path.dirname(res['placed']))}に置きました" if res.get("placed") else ""))
        if not res["pass"]:
            rep["ok"] = False
        elif kind == "lesson" and rep.get("out"):
            # 合格したら途中のファイル(字幕の下書き・音の照合用)を消す。指示書・報告・Final Cut用は作り直しに使うので残す(C1)
            base = os.path.splitext(rep["out"])[0]
            for ext in (".ass", ".bgm.f32", ".audio.json"):
                try:
                    os.remove(base + ext)
                except OSError:
                    pass
    except Exception as e:
        rep["autocheck_error"] = str(e)
        log(f"  自動点検ができませんでした: {e}")


def job_spec(path, log, progress, suffix=None):
    """AI が書いた指示書(spec.json)からそのまま作る。
    suffix があれば、書き出し済みの spec.json を、カット・字幕・音はそのままに今の置き方で作り直す(元の版は上書きしない。12/18 横いっぱい)。"""
    S = json.load(open(path))
    for k in list(rules.LAYOUT):   # 置き方は今の決まりを使う
        S.pop(k, None)
    if suffix:
        S["out"] = os.path.join(os.path.dirname(S.get("out") or os.path.join(out_dir(), "レッスンショート", "x")),
                                os.path.splitext(os.path.basename(S.get("out") or path.replace(".spec.json", ".mov")))[0] + suffix + ".mov")
    elif not S.get("out") or not os.path.isdir(os.path.dirname(S["out"])):
        S["out"] = os.path.join(out_dir(), "指示書から", f"{_stamp()}_{safe_name(S.get('title1', 'short'))}.mov")
    from engine.common import real_path as _rp   # 素材を移していても見つける(12/18)
    for k, v in list(S.items()):
        if isinstance(v, str) and v.startswith("/") and os.path.splitext(v)[1].lower() in (".mp4", ".mov", ".wav", ".m4a", ".mp3", ".aif", ".aiff"):
            S[k] = _rp(v)
    if S.get("bgm") and not os.path.exists(S["bgm"]):
        S["bgm"] = BGM_DEFAULT
    rep, S2, caps2, tail = lesson_short.render(S, log=log, progress=progress)
    rep["fcpxml"] = fx.export_short(S2, caps2, tail, S2["out"][:-4] + "_FinalCut用.fcpxml")
    rep["caps"] = [{"t": t, "e": e, "text": x} for t, e, x in caps2]
    rep["caps_from"] = "fixed"
    if suffix:
        try:
            from engine.common import FFMPEG, run as _run
            mo = rep.get("out") or S2["out"]
            pv = os.path.splitext(mo)[0] + "_確認用.mp4"
            _run([FFMPEG, "-y", "-v", "error", "-i", mo, "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "320k",
                  "-movflags", "+faststart", pv])
            rep["preview"] = pv
        except Exception as e:
            rep["preview_error"] = str(e)
        _autocheck(rep, "lesson", log)
    return rep


def _dropbox_list_path():
    return os.path.join(out_dir(), "確認待ち", "_Dropboxへの写し.json")


def _dropbox_note(src, dst):
    """Dropbox へ写した記録(あとで OK が出たら消すため)。最新 500 件まで"""
    p = _dropbox_list_path()
    try:
        L = json.load(open(p))
    except (OSError, ValueError):
        L = []
    L.append({"src": src, "dst": dst, "date": time.strftime("%Y-%m-%d %H:%M")})
    os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump(L[-500:], open(p + ".tmp", "w"), ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)


def _dropbox_cleanup(name):
    """日本語OKが出たロングについて、Dropbox の 確認用/ に写した確認用を消す(アプリが写したものだけ)"""
    p = _dropbox_list_path()
    try:
        L = json.load(open(p))
    except (OSError, ValueError):
        return []
    stem = os.path.splitext(os.path.basename(name))[0]
    gone, keep = [], []
    for x in L:
        d = x.get("dst", "")
        sb = os.path.splitext(os.path.basename(x.get("src", "")))[0]
        # 名前が同じか、名前のすぐ後ろが「_」のものだけ(「レッスン1」で「レッスン10」を消さない。12/22 点検係)
        if stem and (sb == stem or sb.startswith(stem + "_")) and "/Dropbox/確認用/" in d:
            try:
                os.remove(d)
                gone.append(d)
                _filelog(f"日本語OKのあと Dropbox の確認用を消した {d}")
            except OSError:
                pass
        else:
            keep.append(x)
    json.dump(keep, open(p, "w"), ensure_ascii=False, indent=1)
    return gone


def job_long_fcpxml(req, log, progress):
    return lesson_long.fcpxml_part(req["keep"], float(req.get("max_sec") or 100), log=log)


def job_live(req, log, progress):
    src = req["src"]
    long_ = req.get("mode") == "long"
    start = float(req["start"])
    dur = (float(req["end"]) - start) if long_ else float(req.get("dur", rules.LIVE_SHORT_LEN))
    if dur <= 0:
        raise EditError("終わりが始まりより前になっています")
    # 他の人の曲は、メロディ(テーマ)を避けてソロなどアドリブから切り出す(12/20 鈴木さん。YouTubeの著作権の検出で収益化が止まるのを防ぐ)
    if not long_ and req.get("cover"):
        for a, b in req.get("theme") or []:   # テーマの区間(元の録画の秒)
            if start < float(b) and float(a) < start + dur:
                raise EditError(f"テーマ（メロディ）の所 {float(a):.0f}〜{float(b):.0f}秒にかかっています。他の人の曲はソロなどアドリブの所から切り出してください")
        if not req.get("theme"):
            ss, se = req.get("song_start"), req.get("song_end")
            if ss is not None and se is not None:
                L = float(se) - float(ss)
                if start < float(ss) + L * rules.COVER_HEAD_PART or start + dur > float(se) - L * rules.COVER_TAIL_PART:
                    log("  △ 他の人の曲：曲の頭か終わりの近くです。テーマ（メロディ）が入っていないか確かめてください")
            else:
                log("  △ 他の人の曲：テーマの所が指定されていません。メロディを避けてアドリブの所か、目で確かめてください")
    if not long_ and dur > 59.5:
        raise EditError("ショートは59秒までにしてください")
    od = os.path.join(out_dir(), "ライブ_1曲" if long_ else "ライブ切り抜き")
    name = req.get("name") or os.path.splitext(os.path.basename(src))[0]
    if req.get("band"):   # バンド名が人の名前だけなら「Band」を付ける(12/16 鈴木さん)
        name = "_".join(x for x in [req.get("date", ""), rules.band_name(req["band"]), req.get("venue", "")] if x)
    if rules.has_hidden_name(name):   # 名前を出さないバンドはファイル名に入れない(12/20)
        log("  名前を出さないバンドなので、ファイル名から名前を外します（日付だけにする）")
        name = rules.hide_names(name) or "ライブ"
    elif req.get("band") and rules.name_needs_permission(req["band"]):
        log(f"  △ 名前の許可を確認: 「{req['band']}」は名前を出してよい記録がありません（題名の案に入れる前に確かめる）")
    base = safe_name(name)
    out = os.path.join(od, f"{_stamp()}_{base}_{int(start)}秒から.mp4")
    note_out(out)
    layout = "horizontal" if long_ else req.get("layout", "crop")
    rep = live.render_live(src, start, dur, out, layout=layout, cx=float(req.get("cx", 0.5)), zoom=float(req.get("zoom", 1.0)),
                           auto_head=req.get("auto_head", True), log=log, progress=progress, frame=req.get("frame"), src_crop=req.get("src_crop"), rotate=req.get("rotate", 0),
                           copy_audio=bool(req.get("copy_audio")))
    if not long_:
        _autocheck(rep, "live", log)
    return rep


def job_check_safe(req, log, progress):
    v = req["path"]
    png = os.path.join(out_dir(), "確認", f"{_stamp()}_{safe_name(os.path.splitext(os.path.basename(v))[0])}_被りチェック.png")
    return verify_any.safe_any(v, png, log=log, progress=progress)


def job_check_audio(req, log, progress):
    log("元の動画と仕上がりの音を読み込んでいます")
    return verify_any.audio_any(req["src"], req["out"], log=log, progress=progress)


def job_marks(src, log, progress):
    return {"marks": live.song_marks(src, log=log)}


def job_long(req, log, progress):
    od = os.path.join(out_dir(), "レッスンロング")
    os.makedirs(od, exist_ok=True)
    return lesson_long.make(req["src"], od, req.get("strength", "ロング"), req.get("fillers", True), True, log=log, progress=progress,
                            audio=req.get("audio") or None)


# ---------- サーバー ----------

def pick_file(prompt="動画を選んでください"):
    if sys.platform != "darwin":
        return None
    scr = f'POSIX path of (choose file with prompt "{prompt}")'
    r = subprocess.run(["osascript", "-e", scr], capture_output=True, text=True)
    return r.stdout.strip() or None


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False, default=float).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n) or b"{}")

    def _foreign(self, post=False):
        """ほかのサイトから送られた命令を断る(点検係 12/16)。Host は自分だけ、POST は Origin も自分だけ。"""
        okh = (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
        if self.headers.get("Host") not in okh:
            return True
        o = self.headers.get("Origin")
        if post and o and o not in tuple("http://" + h for h in okh):
            return True
        if post and not o:
            ref = self.headers.get("Referer") or ""
            if ref and not ref.startswith(tuple("http://" + h + "/" for h in okh)):
                return True
        return False

    def do_GET(self):
        if self._foreign():
            return self.send_error(403)
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ("/", "/index.html"):
            return self._file(os.path.join(HERE, "static", "index.html"))
        if u.path.startswith("/static/"):
            return self._file(os.path.join(HERE, "static", os.path.basename(u.path)))
        if u.path == "/media":
            return self._file(unquote(q["p"][0]), media=True)
        if u.path == "/api/job":
            J = JOBS.get(q["id"][0])
            return self._json(J or {"state": "なし"})
        if u.path == "/api/ja_list":   # ロング動画の日本語OK待ち/OK済み
            from engine import jagate
            return self._json({"items": jagate.listing()})
        if u.path == "/api/foreign_ok":   # 外国語の作業を始めてよいか(?name=元動画の名前)。翻訳担当は始める前に必ず聞く
            from engine import jagate
            b = jagate.blocked(*q.get("name", []))
            return self._json({"ok": not b, "blocked": b})
        if u.path == "/api/pending":   # 確認待ちの一覧(自動点検に合格したもの)
            from engine import okqueue
            return self._json({"items": okqueue.pending(out_dir())})
        if u.path == "/api/jobs":   # 作業の一覧(新しい順)
            L = sorted(JOBS.values(), key=lambda J: -J["t0"])[:30]
            return self._json({"jobs": [{"id": J["id"], "state": J["state"], "progress": J["progress"], "last": (J["log"] or [""])[-1][:120]} for J in L]})
        if u.path == "/api/dub/list":
            return self._json({"folders": dub.folders()})
        if u.path == "/api/heavy":   # 重い作業の順番待ちを見る(heavy-status)
            from engine import common as _c
            return self._json(_c.heavy_status())
        if u.path == "/api/env":
            return self._json({"whisper": tr.available(), "libass": has_libass(), "out": out_dir(), "bgm": os.path.exists(BGM_DEFAULT),
                               "rules": {"promo": rules.PROMO_TEXT, "bgm_db": rules.BGM_DB, "live_len": rules.LIVE_SHORT_LEN}})
        self.send_error(404)

    def do_POST(self):
        if self._foreign(post=True):
            return self.send_error(403)
        u = urlparse(self.path)
        try:
            b = self._body()
            if u.path == "/api/pick":
                return self._json({"path": pick_file(b.get("prompt", "動画を選んでください"))})
            if u.path == "/api/align":   # 切り抜きが元の録画の何秒からかを音で探す
                from engine import align
                return self._json(align.find_start(b["clip"], b["src"], float(b["around"]), float(b.get("window", 120))))
            if u.path == "/api/ls":   # フォルダの中身(外付けHDDの録画を探すとき)
                d = b["path"]
                try:
                    names = sorted(os.listdir(d))
                except OSError as e:
                    return self._json({"error": f"{type(e).__name__}: {e}"})
                return self._json({"path": d, "items": [{"name": n, "dir": os.path.isdir(os.path.join(d, n))} for n in names if not n.startswith(".")]})
            if u.path == "/api/still":   # 元の録画の1コマを静止画に(寄せる枠・向きを決めるため)
                from engine.common import FFMPEG, real_path, run as _run
                d = os.path.join(out_dir(), "確認", "静止画")
                os.makedirs(d, exist_ok=True)
                o = os.path.join(d, safe_name(f"{os.path.splitext(os.path.basename(b['path']))[0]}_{float(b['t']):.1f}") + ".jpg")
                vf = {"90": "transpose=1,", "-90": "transpose=2,", "180": "hflip,vflip,"}.get(str(b.get("rotate", "")), "")
                _run([FFMPEG, "-y", "-v", "error", "-ss", str(float(b["t"])), "-i", real_path(b["path"]), "-frames:v", "1",
                      "-vf", vf + "scale=960:-2", o])
                return self._json({"jpg": o})
            if u.path == "/api/autocheck":   # 書き出し済みの1本を、あとから自動点検する
                return self._json({"job": new_job(job_autocheck, b)})
            if u.path == "/api/probe":
                return self._json(probe(b["path"]))
            if u.path == "/api/transcribe":
                return self._json({"job": new_job(job_transcribe, b["path"])})
            if u.path == "/api/lesson_short":
                return self._json({"job": new_job(job_lesson_short, b)})
            if u.path == "/api/spec":   # {"path": spec.json, "suffix": "_横いっぱい"(作り直しのとき)}
                return self._json({"job": new_job(job_spec, b["path"], suffix=b.get("suffix"))})
            if u.path == "/api/live":
                return self._json({"job": new_job(job_live, b)})
            if u.path == "/api/marks":
                return self._json({"job": new_job(job_marks, b["path"])})
            if u.path == "/api/long":
                return self._json({"job": new_job(job_long, b)})
            if u.path == "/api/long_level":   # 書き出し済みのロングに話と演奏の音量そろえを入れ直す {"keep": _残す範囲.json}
                return self._json({"job": new_job(lambda r, log, progress: lesson_long.relevel(r["keep"], log=log, progress=progress), b)})
            if u.path == "/api/long_preview":   # ロングの確認用(720p)。{"keep": _残す範囲.json}
                return self._json({"job": new_job(lambda r, log, progress: lesson_long.preview(r["keep"], log=log, progress=progress, max_sec=r.get("max_sec")), b)})
            if u.path == "/api/to_dropbox":   # 確認用を Dropbox の確認フォルダへ写す {"src": 書き出しの中のファイル, "rel": "sns_queue/確認用_スマホ_…/名前.mp4"}
                import shutil
                db = os.path.expanduser("~/Library/CloudStorage/Dropbox")
                src, rel = os.path.realpath(b["src"]), b["rel"]
                if not src.startswith(os.path.realpath(out_dir()) + "/") or ".." in rel or not rel.startswith(("sns_queue/確認用_", "確認用/")):
                    return self._json({"error": "写せる場所ではありません"})
                if rules.has_hidden_name(rel):   # 名前を出さないバンド(12/20)
                    return self._json({"error": "名前を出さないバンドの名前がファイル名に入っています。日付だけの名前にしてください"})
                if rel.startswith("確認用/"):
                    # Dropbox の無料の枠を守る(アプリの決まり C、12/22 点検係): 大きい全編は写さず「最初の数分」版にする。名前の頭に日付を付け、整理係が日付で片付けられるようにする
                    mb = os.path.getsize(src) / 1e6
                    if mb > rules.DROPBOX_CHECK_MAX_MB:
                        return self._json({"error": f"{mb:.0f}MB あって大きすぎます（{rules.DROPBOX_CHECK_MAX_MB}MBまで）。最初の数分の確認用（/api/long_preview の max_sec）を写してください"})
                    bn = os.path.basename(rel)
                    if not re.match(r"\d{4}-\d{2}-\d{2}_", bn):
                        rel = os.path.join(os.path.dirname(rel), time.strftime("%Y-%m-%d_") + bn)
                dst = os.path.join(db, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copyfile(src, dst + ".part")
                os.replace(dst + ".part", dst)
                _filelog(f"Dropboxへ写した {src} → {rel}")
                _dropbox_note(src, dst)
                return self._json({"ok": True, "dst": dst})
            if u.path == "/api/long_fcpxml":   # ロングの頭から max_sec 秒だけの Final Cut 用 {"keep": _残す範囲.json, "max_sec": 100}
                return self._json({"job": new_job(job_long_fcpxml, b)})
            if u.path == "/api/mistake":
                # 鈴木さんの直しが入ったときの記録(12/20)。kind は lesson / live:縦 / live:寄せ / long など
                from engine import review
                return self._json(review.mistake(out_dir(), b.get("kind") or "lesson", b.get("note", "")))
            if u.path == "/api/review_state":
                from engine import review
                return self._json(review.load(out_dir()))
            if u.path == "/api/check_safe":
                return self._json({"job": new_job(job_check_safe, b)})
            if u.path == "/api/check_audio":
                return self._json({"job": new_job(job_check_audio, b)})
            if u.path == "/api/dub/start":
                return self._json(dub.start(b["dir"], b.get("telop"), b.get("out"), b.get("video")))
            if u.path == "/api/dub/stop":
                return self._json(dub.stop(b["dir"], b.get("out")))
            if u.path == "/api/dub/telop_scan":
                return self._json(dub.telop_scan(b["dir"], b.get("video")))
            if u.path == "/api/dub/status":
                return self._json(dub.status(b["dir"], b.get("out")))
            if u.path == "/api/reveal":
                if sys.platform == "darwin":
                    subprocess.run(["open", "-R", b["path"]])
                return self._json({"ok": True})
            if u.path == "/api/approve":   # 鈴木さんの OK ボタン。予約・アップ係に置く
                from engine import okqueue
                try:
                    rec = okqueue.approve(out_dir(), b["name"], b.get("hash"), log=lambda m: _filelog("OK " + m))
                except ValueError as e:
                    _filelog(f"OK {b.get('name')} 受け付けず: {e}")
                    return self._json({"error": str(e)})
                _filelog(f"OK 鈴木さんが画面で押した {b['name']} 予約 {len(rec.get('placed', []))}件 失敗 {len(rec.get('errors', []))}件 置かず {len(rec.get('late', []))}件")
                for m in rec.get("late", []):
                    _filelog(f"OK 置かなかった下書き(担当が日時や形を直して出し直す) {b['name']}: {m}")
                return self._json(rec)
            if u.path == "/api/ja_ok":   # 鈴木さんの「日本語OK」ボタン(押すのは鈴木さんだけ)
                from engine import jagate
                try:
                    it = jagate.mark_ok(b["name"])
                except ValueError as e:
                    return self._json({"error": str(e)})
                _filelog(f"日本語OK 鈴木さんが画面で押した {b['name']}")
                # OK が出たロングの確認用は、Dropbox の 確認用/ からすぐ消す(無料の枠を守る。12/22 点検係)
                it = dict(it, dropbox_removed=_dropbox_cleanup(b["name"]))
                return self._json(it)
            if u.path == "/api/cancel":   # {"id":..} で1本、なしで全部止める
                return self._json({"stopped": cancel(b.get("id"))})
            if u.path == "/api/quit":
                # 作業中に入れ直すと ffmpeg が取り残されて二重に書き出すので断る(点検係 12/16)
                busy = [J["id"] for J in JOBS.values() if J["state"] == "作業中"]
                if busy and not b.get("after_stop"):
                    return self._json({"ok": False, "error": "作業中なので入れ直せません。止めるボタンで止めるか、終わるのを待ってください"}, 409)   # 作り直した部品を読み込むため、サーバーを自分で起動し直す(窓に頼らない。12/16 Chromeで開く形に)
                def _restart():
                    try:
                        os.execv(sys.executable, [sys.executable] + sys.argv)
                    except Exception:
                        os._exit(0)
                threading.Timer(0.3, _restart).start()
                return self._json({"ok": True})
            if u.path == "/api/first_sound":
                t = live.first_sound(b["path"], float(b["t"]))
                return self._json({"t": t if t is not None else float(b["t"])})
        except EditError as e:
            return self._json({"error": str(e)}, 400)
        except Exception as e:
            return self._json({"error": f"{e}"}, 500)
        self.send_error(404)

    def _file(self, p, media=False):
        if not os.path.isfile(p):
            return self.send_error(404)
        size = os.path.getsize(p)
        ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
        if p.lower().endswith(".mov"):
            ctype = "video/quicktime"
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                if m.group(2):
                    end = min(int(m.group(2)), size - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with open(p, "rb") as f:
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass


RESUMABLE.update({"job_lesson_short": job_lesson_short, "job_live": job_live, "job_autocheck": job_autocheck})


def main():
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    except OSError:
        # もう起動している
        webbrowser.open(f"http://127.0.0.1:{PORT}/")
        return
    print(f"動画編集アプリ: http://127.0.0.1:{PORT}/")
    try:
        again = resume_queue()
        if again:
            print("前回の続きを並べ直しました", again)
    except Exception as e:
        print("前回の続きを並べられません", e)
    try:  # 鈴木さんの好みの一覧を、アプリのフォルダに書き出しておく
        from engine import prefs
        prefs.write_md(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "鈴木さんの好み.md"))
    except Exception as e:
        print("好みの一覧を書き出せません", e)
    if os.environ.get("VE_NO_BROWSER") != "1":
        threading.Timer(0.8, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}/")).start()
    srv.serve_forever()


if __name__ == "__main__":
    main()
