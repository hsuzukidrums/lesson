"""ライブ演奏の切り出し。音は元ファイルのパケットをそのままコピーする(加工しない)。

- 縦の切り抜き(ショート・インスタ・X用): 20〜30秒。横の録画を「縦に切る(高さはそのまま=足元まで入る)」
  か「横のまま中央に置いて上下ぼかし」。縦撮りの素材はそのまま。文字は重ねない。
- 1曲まるごと(ビリビリ・YouTube用): 横長のまま。頭は再生0.5秒で最初の音、終わりは拍手が始まってから。
音が標準より小さいときだけ全体を一律に上げる(このときだけ音は PCM で書き出す)。
最後に必ず元の音と照合する。
"""
import os
import shutil
import tempfile

import numpy as np

from . import rules
from .checks import verify_same
from .common import FFMPEG, EditError, frames_db, load_pcm, loudness, probe, run


def first_sound(src, around, search=4.0):
    """around 秒の近くで、演奏の音が立ち上がる瞬間を探す(50ms ごとの音の大きさの急な上がり)。"""
    sr = 16000
    a0 = max(0, around - 1.0)
    x = load_pcm(src, start=a0, dur=search + 1.0, sr=sr, mono=True)
    db = frames_db(x, sr, hop=0.05)
    if len(db) < 8:
        return None
    floor = np.percentile(db, 20)
    for i in range(6, len(db)):
        prev = db[max(0, i - 6):i].mean()
        if db[i] > prev + 6 and db[i] > floor + 10:
            return a0 + i * 0.05
    return None


def song_marks(src, log=None):
    """1曲の切れ目の候補(MC や曲間の静かな所)。秒のリスト。"""
    info = probe(src)
    sr = 8000
    x = load_pcm(src, sr=sr, mono=True)
    db = frames_db(x, sr, hop=1.0)
    if len(db) < 30:
        return []
    k = 5
    sm = np.convolve(db, np.ones(k) / k, mode="same")
    hi = np.percentile(sm, 80)
    low = sm < hi - 12
    marks, s = [], None
    for i, v in enumerate(list(low) + [False]):
        if v and s is None:
            s = i
        if not v and s is not None:
            if i - s >= 4:
                marks.append([float(s), float(i)])
            s = None
    if log:
        log(f"  曲の切れ目の候補 {len(marks)}か所（{info['duration'] / 60:.0f}分の録画）")
    return marks


def _cut_audio(src, start, dur, out, gain_db, info):
    if not gain_db:
        ext = ".m4a" if info["acodec"] in ("aac", "alac") else ".mov"
        p = out + ".a" + ext
        run([FFMPEG, "-y", "-v", "error", "-ss", f"{start:.6f}", "-i", src, "-t", f"{dur:.6f}", "-map", "0:a:0", "-vn",
             "-c:a", "copy", "-copypriorss", "0", p])
        return p, "copy"
    # 一律に上げる(ゲインだけ)。PCM で書くので音質は変わらない
    x = load_pcm(src, start=start, dur=dur, ch=info["ch"])
    y = (x * 10 ** (gain_db / 20)).astype(np.float32)
    raw = out + ".a.f32"
    y.tofile(raw)
    p = out + ".a.mov"
    run([FFMPEG, "-y", "-v", "error", "-f", "f32le", "-ar", str(info["sr"]), "-ac", str(info["ch"]), "-i", raw, "-c:a", "pcm_s24le", p])
    os.remove(raw)
    return p, "pcm"


def _gain_for(src, start, dur, info):
    x = load_pcm(src, start=start, dur=dur, ch=info["ch"])
    lufs, tp = loudness(x, info["sr"])
    return rules.uniform_gain_db(lufs, tp), lufs, tp


def render_live(src, start, dur, out, layout="horizontal", cx=0.5, zoom=1.0, auto_head=True, log=print, progress=None, frame=None,
                src_crop=None, rotate=0, copy_audio=False):
    """copy_audio: 公開版と同じ中身に切り直すときなど、音量も上げずに元のまま写す(12/19)。
    layout: horizontal(横のまま) / crop(縦に切る) / fit(横を中央・上下ぼかし) / vertical(縦撮りをそのまま)
    frame: [x,y,w,h](0〜1)。引きの画を、メンバー全員が映る範囲でなるべくアップにする枠(12/16 鈴木さんの決まり)。
    枠は元と同じ縦横比で、切り取ってから元の大きさに戻す。
    src_crop: [x,y,w,h](ピクセル)。元の映像の一部だけを使う(例: 縦の書き出しの中央に置いた横の映像だけを取り出す)。
    rotate: 90(時計回り) / -90(反時計回り) / 180。絵が横に寝ている録画を、床が下に来るよう回す(12/16)。src_crop は回したあとの絵の座標。"""
    from .common import real_path
    src = real_path(src)
    info = probe(src)
    on = None
    if auto_head:
        on = first_sound(src, start)
        if on is None:
            log("  はっきりした音の立ち上がりが見つからないので、押した所から始めます")
        elif abs(on - start) < 4.0:
            start = max(0.0, on - rules.LIVE_HEAD)
            log(f"  最初の音 {on:.2f}秒 → 頭を {start:.2f}秒 にしました（0.5秒で音が鳴る）")
    if start + dur > info["duration"] + 0.01:
        dur = info["duration"] - start
    gain, lufs, tp = _gain_for(src, start, dur, info)
    if copy_audio:
        gain = 0.0
    log(f"  音量 {lufs:.1f} LUFS / ピーク {tp:.1f} dB → {'そのまま（コピー）' if not gain else f'全体を一律に {gain:+.1f} dB'}")
    td = tempfile.mkdtemp(prefix="ve_live_")
    try:
        tmp = os.path.join(td, "x")
        a_path, amode = _cut_audio(src, start, dur, tmp, gain, info)
        if progress:
            progress(0.15)
        w, h = info["width"], info["height"]
        pre = ""
        rot = int(rotate or 0) % 360
        if rot in (90, 270):
            pre = ("transpose=1," if rot == 90 else "transpose=2,")
            w, h = h, w
            log(f"  絵を{'時計回り' if rot == 90 else '反時計回り'}に90度回します（床が下に来るように）")
        elif rot == 180:
            pre = "hflip,vflip,"
            log("  絵を180度回します")
        if src_crop:
            cx0, cy0, cw0, ch0 = [int(v) for v in src_crop]
            pre += f"crop={cw0 // 2 * 2}:{ch0 // 2 * 2}:{cx0}:{cy0},"
            w, h = cw0 // 2 * 2, ch0 // 2 * 2
        if frame and float(frame[2]) < 0.995:
            fx, fy, fw = float(frame[0]), float(frame[1]), float(frame[2])
            fw = max(fw, rules.LIVE_FRAME_MIN)
            cw_, ch2 = int(w * fw) // 2 * 2, int(h * fw) // 2 * 2
            x_, y_ = int(min(max(0, fx * w), w - cw_)), int(min(max(0, fy * h), h - ch2))
            pre += f"crop={cw_}:{ch2}:{x_}:{y_},scale={w}:{h}:flags=lanczos,"
            log(f"  引きの画を寄せます（元の{fw * 100:.0f}%の範囲）")
        if layout == "horizontal":
            vf = "null"
        elif layout == "vertical":
            vf = "scale=1080:1920:force_original_aspect_ratio=decrease:flags=lanczos,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black"
        elif layout == "crop":
            ch_ = int(h / zoom) // 2 * 2
            cw = int(ch_ * 9 / 16) // 2 * 2
            x0 = int(min(max(0, cx * w - cw / 2), w - cw))
            y0 = h - ch_  # 下ぞろえ(足元を切らない)
            vf = f"crop={cw}:{ch_}:{x0}:{y0},scale=1080:1920:flags=lanczos"
        elif layout == "fit":
            vf = None
        else:
            raise EditError("置き方が不明です")
        vtmp = os.path.join(td, "v.mp4")
        cmd = [FFMPEG, "-y", "-v", "error", "-ss", f"{start:.6f}", "-i", src, "-t", f"{dur:.6f}", "-an"]
        if layout != "fit":
            cmd += ["-map", "0:v:0"]
        if layout == "fit":   # 元の映像を一緒に出さない(12/16 横のまま出ていた不具合)
            cmd += ["-filter_complex", f"[0:v]{pre}split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:3[bg];[b]scale=1080:-2:flags=lanczos[fg];[bg][fg]overlay=0:(H-h)/2,format=yuv420p[v]", "-map", "[v]"]
        else:
            cmd += ["-vf", pre + vf + ",format=yuv420p"]
        cmd += ["-c:v", "libx264", "-preset", "slow", "-crf", "17", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", vtmp]
        log("映像を書き出しています")
        run(cmd)
        if progress:
            progress(0.8)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        if amode == "pcm" and not out.endswith(".mov"):
            out = os.path.splitext(out)[0] + ".mov"
        run([FFMPEG, "-y", "-v", "error", "-i", vtmp, "-i", a_path, "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-shortest", "-movflags", "+faststart", out])
    finally:
        shutil.rmtree(td, ignore_errors=True)
    if layout != "horizontal":
        vi = probe(out)
        if (vi["width"], vi["height"]) != (1080, 1920):
            raise EditError(f"縦 1080x1920 になっていません（{vi['width']}x{vi['height']}）")
    # 向きの確認用の静止画(V10。床が下に来ているかを目で見る)と、確認用の mp4(V11)
    chk = os.path.join(os.path.dirname(out), "確認")
    os.makedirs(chk, exist_ok=True)
    still = os.path.join(chk, os.path.splitext(os.path.basename(out))[0] + "_向き.jpg")
    try:
        run([FFMPEG, "-y", "-v", "error", "-ss", f"{min(3.0, dur / 2):.2f}", "-i", out, "-frames:v", "1", "-vf", "scale=360:-2", still])
    except Exception:
        still = None
    preview = out
    if out.endswith(".mov"):
        preview = os.path.splitext(out)[0] + "_確認用.mp4"
        run([FFMPEG, "-y", "-v", "error", "-i", out, "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-movflags", "+faststart", preview])
    log("元の音と照合しています")
    v = verify_same(out, src, start, dur, gain)
    rep = {"out": out, "start": round(start, 3), "duration": round(dur, 3), "layout": layout, "gain_db": gain,
           "loudness_before": round(lufs, 1), "audio_check": v, "ok": v["pass"],
           "still": still, "preview": preview, "rotate": rot,
           "src_crop": list(src_crop) if src_crop else None, "frame": list(frame) if frame and float(frame[2]) < 0.995 else None}
    from . import prefs
    rep["prefs"] = prefs.summary(prefs.check_live(rep, frame if frame and float(frame[2]) < 0.995 else None, layout,
                                                  on if on is not None and abs(on - start - rules.LIVE_HEAD) < 0.05 else None))
    rep["ok"] = rep["ok"] and rep["prefs"]["all_ok"]
    return rep
