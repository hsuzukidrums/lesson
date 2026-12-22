"""レッスンのロング: 口ぐせ・無音を詰めたジェットカットを、Final Cut で開けるファイル(FCPXML)にする。
元の動画を直接参照するだけで、音も映像も書き換えない。切りすぎ・切り残しは Final Cut 上で直せる。"""
import json
import os
import re

from . import jetcut, rules
from .common import EditError, probe
from .fcpxml import export_cuts
from .transcribe import transcribe


def make(src, out_dir, strength="ロング", remove_fillers=True, use_words=True, log=print, progress=None, audio=None):
    """audio = 別撮りの録音(あれば)。映像はカメラ、音は録音を使う(12/17 鈴木さんの編集3本とも同じ)。"""
    info = probe(src)
    voff = 0.0
    asrc = src
    if audio:
        from .align import offset_between
        voff = offset_between(src, audio)
        asrc = audio
        log(f"  別撮りの録音を使います(録音はカメラより {voff:+.2f}秒)")
    words = []
    if use_words:
        try:
            tr = transcribe(asrc, log=log, progress=(lambda p: progress(p * 0.7)) if progress else None)
            words = tr["words"]
        except EditError as e:
            log(str(e) + "（音の大きさだけで詰めます）")
    log("ジェットカットの位置を決めています")
    end = info["duration"] + voff
    rs = jetcut.keep_ranges(asrc, max(0.0, voff), end, words, strength, info["fps"], remove_fillers, log=log)
    takes = greeting_takes(words)
    if takes:   # 冒頭のあいさつは言い直しも全部残し、鈴木さんが選ぶ(12/17)
        rs = _union(rs, [[max(0.0, a - 0.1), b + 0.15] for a, b in takes])
        log(f"  冒頭のあいさつ {len(takes)}テイクを全部残しました(Final Cut の印「あいさつ1〜」から選んでください): "
            + "、".join(f"{a:.1f}秒" for a, _ in takes))
    lv = None
    gains = None
    if getattr(rules, "LONG_LEVEL", True):   # 話と演奏の音量をそろえる(場面ごとに一律の音量だけ。12/18 鈴木さん OK)
        from . import level
        log("話と演奏の音量をそろえています(場面ごとに一律に上げ下げするだけ)")
        lv = level.plan(asrc, max(0.0, voff), end, log=log)
        rk = level.split_ranges(rs, lv["zones"])
        rs = [r[:2] for r in rk]
        gains = [level.zone_gain(r, lv["gain"]) for r in rk]
    name = os.path.splitext(os.path.basename(src))[0]
    path = os.path.join(out_dir, f"{name}_ジェットカット_FinalCut用.fcpxml")
    n, total = export_cuts(src, rs, path, name=f"{name} ジェットカット",
                           markers=[(a, f"あいさつ{i}") for i, (a, _) in enumerate(takes, 1)],
                           titles=[(a, rules.LONG_NAME_SEC, rules.LONG_NAME_TELOP) for a, _ in takes],   # あいさつと同時に名前(12/17)
                           audio=audio, voff=voff, gains=gains)
    json.dump({"src": src, "audio": audio, "voff": voff, "ranges": rs, "greeting_takes": takes, "level": lv}, open(path[:-7] + "_残す範囲.json", "w"), ensure_ascii=False)
    from . import jagate
    jagate.add_pending(src, path)
    log("  日本語OK待ちに入れました(鈴木さんの日本語OKが出るまで、翻訳・外国語の字幕・吹き替え・サムネは始めません)")
    if progress:
        progress(1.0)
    return {"out": path, "clips": n, "before_min": round(info["duration"] / 60, 1), "after_min": round(total / 60, 1),
            "greeting_takes": takes, "ok": True, "level_steps": (lv or {}).get("steps") or []}


GREET_WITHIN = 600.0   # 冒頭のあいさつを探す範囲(秒)


def greeting_takes(words):
    """「はい、こんにちは。ドラマーの鈴木宏紀です。」の言い直しをすべて見つける。[(始め, 終わり)]"""
    ws = [(float(s), float(e), str(w)) for s, e, w in words if float(s) < GREET_WITHIN]
    text, idx = "", []
    for k, (s, e, w) in enumerate(ws):
        for ch in w:
            text += ch
            idx.append(k)
    out = []
    for m in re.finditer(r"こんにち[はわ]", text):
        k0 = idx[m.start()]
        a = ws[k0][0]
        # 直前の「はい」から
        pre = text[max(0, m.start() - 6):m.start()]
        j = pre.rfind("はい")
        if j >= 0:
            a = ws[idx[max(0, m.start() - 6) + j]][0]
        # 「鈴木宏紀です」まで(なければ4秒)
        rest = text[m.end():m.end() + 30]
        mm = re.search(r"(鈴木|すずき)[^。]{0,6}?(です|でーす)", rest)
        b = ws[idx[m.end() + mm.end() - 1]][1] if mm else min(ws[-1][1], ws[k0][1] + 4.0)
        if out and a < out[-1][1]:
            continue
        out.append((round(a, 2), round(b, 2)))
    return out


def _union(rs, add):
    allr = sorted([list(r) for r in rs] + [list(r) for r in add])
    res = []
    for a, b in allr:
        if res and a <= res[-1][1]:
            res[-1][1] = max(res[-1][1], b)
        else:
            res.append([a, b])
    return res


def preview(keep_json, log=print, progress=None, max_sec=None):
    """ロングの確認用(軽い 720p)。_残す範囲.json のとおり、映像はカメラ・音は録音(あれば)でつなぐ。
    音は元のまま(つなぐだけ。確認用なのでつなぎ目のフェードは入れない)。"""
    from .common import FFMPEG, run
    J = json.load(open(keep_json))
    src, audio, voff, rs = J["src"], J.get("audio"), float(J.get("voff") or 0), J["ranges"]
    out = keep_json.replace("_残す範囲.json", "_確認用.mp4" if not max_sec else f"_確認用_最初{int(max_sec // 60)}分.mp4")
    if max_sec:   # 最初の数分だけ(出来の確認用。12/18)
        cut, acc = [], 0.0
        for a, b in rs:
            if acc >= max_sec:
                break
            b = min(b, a + (max_sec - acc))
            cut.append([a, b])
            acc += b - a
        rs = cut
    vsel = "+".join(f"between(t,{a - voff:.3f},{b - voff:.3f})" for a, b in rs)
    lv = J.get("level")
    vol = ""
    if lv and lv.get("zones"):   # 話と演奏の場面ごとの一律の音量(FCPXML と同じ)
        from . import level as _lvm
        base = 10 ** (lv["gain"]["talk"] / 20)
        terms = []
        for z in lv["zones"]:
            d = 10 ** (_lvm.zone_gain(z, lv["gain"]) / 20) - base
            if abs(d) > 1e-6:
                terms.append(f"between(t,{z[0]:.3f},{z[1]:.3f})*{d:.6f}")
        vol = f"volume='{base:.6f}" + "".join("+" + x for x in terms) + "':eval=frame,"
    asel = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in rs)
    total = sum(b - a for a, b in rs)
    fc = (f"[0:v]select='{vsel}',setpts=N/FRAME_RATE/TB,scale=-2:720[v];"
          f"[1:a]{'asetnsamples=n=48:p=0,' if vol else ''}{vol}aselect='{asel}',asetpts=N/SR/TB,apad[a]")
    log(f"  確認用を作っています(720p、{total / 60:.1f}分)")
    run([FFMPEG, "-y", "-v", "error", "-i", src, "-i", audio or src, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
         "-t", f"{total:.3f}", "-r", "30", "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-c:a", "aac", "-b:a", "160k",
         "-movflags", "+faststart", out], log=log)
    share = None
    db = os.path.expanduser("~/Library/CloudStorage/Dropbox")
    if os.path.isdir(db):   # 鈴木さんがスマホでも見られるよう Dropbox の「確認用」にも写す
        import shutil
        dd = os.path.join(db, "確認用")
        os.makedirs(dd, exist_ok=True)
        share = os.path.join(dd, os.path.basename(out))
        shutil.copyfile(out, share + ".part")
        os.replace(share + ".part", share)
        log(f"  Dropbox の 確認用 にも写しました")
    if progress:
        progress(1.0)
    return {"out": out, "dropbox": share, "min": round(total / 60, 1), "ok": True}


def relevel(keep_json, log=print, progress=None):
    """書き出し済みのロングに、話と演奏の音量そろえ(12/18)を後から入れて Final Cut 用を作り直す。聞き取りはやり直さない。"""
    from . import level
    J = json.load(open(keep_json))
    src, audio, voff = J["src"], J.get("audio"), float(J.get("voff") or 0)
    asrc = audio or src
    rs = [[a, b] for a, b in J["ranges"]]
    end = max(b for _, b in rs)
    lv = level.plan(asrc, max(0.0, voff), end, log=log)
    rk = level.split_ranges(rs, lv["zones"])
    rs2 = [r[:2] for r in rk]
    gains = [level.zone_gain(r, lv["gain"]) for r in rk]
    takes = J.get("greeting_takes") or []
    path = keep_json.replace("_残す範囲.json", ".fcpxml")
    name = os.path.splitext(os.path.basename(src))[0]
    n, total = export_cuts(src, rs2, path, name=f"{name} ジェットカット",
                           markers=[(a, f"あいさつ{i}") for i, (a, _) in enumerate(takes, 1)],
                           titles=[(a, rules.LONG_NAME_SEC, rules.LONG_NAME_TELOP) for a, _ in takes],
                           audio=audio, voff=voff, gains=gains)
    J.update({"ranges": rs2, "level": lv})
    json.dump(J, open(keep_json, "w"), ensure_ascii=False)
    if progress:
        progress(1.0)
    return {"out": path, "clips": n, "gain": lv["gain"], "ok": True}


def fcpxml_part(keep_json, max_sec, log=print):
    """_残す範囲.json の頭から max_sec 秒だけを Final Cut 用に書き出す(12/20 鈴木さん「final cutでok版に編集するのでxml出して」)。
    素材(カメラ・録音)はそのまま参照する。場面ごとの音量・あいさつの印・名前のテロップも全体版と同じ。
    鈴木さんが直した版は「鈴木さんの直し」フォルダに置いてもらい、あとで比べて決まりに入れる(アプリの決まり G)。"""
    from .fcpxml import export_cuts
    J = json.load(open(keep_json))
    src, audio, voff = J["src"], J.get("audio"), float(J.get("voff") or 0)
    cut, acc = [], 0.0
    for a, b in J["ranges"]:
        if acc >= max_sec - 1e-3:
            break
        b = min(b, a + (max_sec - acc))
        cut.append([a, b])
        acc += b - a
    lv = J.get("level")
    gains = None
    if lv and lv.get("zones"):
        from . import level
        rk = level.split_ranges(cut, lv["zones"])
        cut = [r[:2] for r in rk]
        gains = [level.zone_gain(r, lv["gain"]) for r in rk]
    end = cut[-1][1] if cut else 0
    takes = [t for t in J.get("greeting_takes") or [] if t[0] < end]
    m, s = divmod(int(round(max_sec)), 60)
    tag = f"最初{m}分{s}秒" if s else f"最初{m}分"
    path = keep_json.replace("_残す範囲.json", f"_{tag}.fcpxml")
    name = os.path.splitext(os.path.basename(src))[0]
    n, total = export_cuts(src, cut, path, name=f"{name} ジェットカット {tag}",
                           markers=[(a, f"あいさつ{i}") for i, (a, _) in enumerate(takes, 1)],
                           titles=[(a, rules.LONG_NAME_SEC, rules.LONG_NAME_TELOP) for a, _ in takes],
                           audio=audio, voff=voff, gains=gains)
    os.makedirs(os.path.join(os.path.dirname(keep_json), "鈴木さんの直し"), exist_ok=True)
    log(f"  Final Cut 用({tag}、{n}クリップ、{total:.1f}秒)を書き出しました")
    return {"out": path, "clips": n, "sec": round(total, 2), "ok": True}
