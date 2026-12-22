"""書き出したあとの自動点検(12/16 鈴木さん「アプリにしてもいいものは既存のアプリに組み込んで」)。

決まった機械的な点検だけをする。合格したものだけを「確認待ち」フォルダに置き、鈴木さん・確認係の確認に回す。
不合格は「要直し」に理由と一緒に置く。字幕の聞き間違い、切り抜きが話として面白いかなどの判断はしない(担当が見る)。

点検の項目:
  K1 大きさ: 縦 1080x1920
  K2 長さ: ショートは 59.5 秒以内
  K3 音: 音量以外は元の素材と同じ(書き出しのときの照合の結果)
  K4 被り: 題名・字幕・生徒募集が、ショートの型(720x1280 を 1080x1920 に広げたもの)の見える範囲に収まる。字幕が出ている全部の時刻で確かめる
  K5 字幕の長さ: 0.8 秒未満の字幕がない
  K10 字幕が聞き取りのまま(指示書なし)なら不合格
  K11 行の頭が「は」「が」などの助詞(注意だけ)
  K6 字幕と声: 字幕の出る時刻が声と 0.3 秒以内(聞き取りが言葉を拾えなかった字幕は数えない。参考として出す)
  K7 向き: 絵が横に寝ていない(ライブは向きの静止画を残す。縦長の素材を回さずに横の書き出しにしていない)
  K8 確認用: 確認用の mp4(H.264+AAC)ができていて、再生できる長さがある
  K13 字幕の抜け: 声があるのに字幕が出ていない所がない(4語・1秒以上。口ぐせ・カウント・最後の募集の間は数えない。注意として出し、Claudeの確認に回す)
  K9 黒い帯: 画の上下左右に、意図しない黒い帯がない(ライブの上下ぼかしの作りは除く)
"""
import json
import os
import re
import shutil
import subprocess

from .common import FFMPEG, probe

CAP_MIN = 0.8
SYNC_TOL = 0.3


def _item(k, ok, note="", warn=False):
    return {"id": k, "ok": bool(ok), "note": note, "warn": warn}


def _black_bars(video, t):
    """t 秒の画の上下左右の黒い帯(ピクセル)。cropdetect を1コマだけ使う。"""
    r = subprocess.run([FFMPEG, "-v", "info", "-ss", f"{max(0.0, t):.2f}", "-i", video, "-frames:v", "3",
                        "-vf", "cropdetect=limit=16:round=2:reset=0", "-f", "null", "-"], capture_output=True, text=True)
    last = None
    for line in r.stderr.splitlines():
        if "crop=" in line:
            last = line.rsplit("crop=", 1)[1].strip()
    if not last:
        return None
    w, h, x, y = [int(v) for v in last.split(":")]
    return {"left": x, "top": y, "right": 1080 - x - w, "bottom": 1920 - y - h}


def run(rep, kind, out_root):
    """rep: 書き出しの報告。kind: "lesson" / "live"。合否と項目を返し、確認待ち/要直し に置く。"""
    from .checks import safe_check
    items = []
    out = rep.get("out")
    if not out or not os.path.exists(out):
        return {"pass": False, "items": [_item("K0", False, "書き出したファイルが見つかりません")]}
    info = probe(out)
    w, h, dur = info.get("width"), info.get("height"), float(info.get("duration") or 0)
    items.append(_item("K1", (w, h) == (1080, 1920), f"{w}x{h}"))
    items.append(_item("K2", dur <= 59.5 + 0.05, f"{dur:.1f}秒"))
    a = rep.get("audio_check") or {}
    items.append(_item("K3", bool(a.get("pass")), "" if a.get("pass") else "元の素材と音量以外の違いがあります"))
    caps = rep.get("caps") or []
    if kind == "lesson":
        times = sorted({round((c["t"] + c["e"]) / 2, 2) for c in caps} | {1.0, max(0.5, dur - 1.0)})
        sc = safe_check(out, [min(dur - 0.2, t) for t in times])
        items.append(_item("K4", sc["pass"], "" if sc["pass"] else "はみ出し: " + "、".join(f"{b['t']}秒" for b in sc["bad"][:5])))
        tg = sc.get("tight") or []
        items.append(_item("K12", not tg, "字幕の左右の余裕が15px未満: " + "、".join(f"{b['t']}秒(x{b['x'][0]}〜{b['x'][1]})" for b in tg[:5]) if tg else "", warn=True))
        short = [c for c in caps if c["e"] - c["t"] < CAP_MIN - 1e-3]
        items.append(_item("K5", not short, "／".join(f"{c['text'][:10]}({c['e'] - c['t']:.2f}秒)" for c in short[:4])))
        sync = rep.get("cap_sync") or []
        hard = [s for s in sync if s.get("voice") is not None]
        soft = [s for s in sync if s.get("voice") is None]
        note = "／".join(f"{s['text'][:8]}({s['at']}→{s['voice']})" for s in hard[:4])
        if soft:
            note += ("　" if note else "") + f"(聞き取りが拾えなかった字幕 {len(soft)}枚は担当が目で確かめる)"
        items.append(_item("K6", not hard, note, warn=True))
        # 聞き取りのままの字幕は確認待ちに回さない(12/17 動画編集プロ)
        items.append(_item("K10", rep.get("caps_from") != "auto", "字幕が聞き取りのままです。文を直して(字幕の指示書)から作り直してください" if rep.get("caps_from") == "auto" else ""))
        gaps = rep.get("cap_gaps") or []
        items.append(_item("K13", not gaps, "／".join(f"{g['t']}〜{g['e']}秒「{g['text']}」" for g in gaps[:4]), warn=True))
        odd = [ln for c in caps for ln in c["text"].split("\n") if re.match(r"^[はがをへ](?![ぁ-ん])|^[はがをへ][、 ]", ln)]
        items.append(_item("K11", not odd, "助詞で始まる行: " + "／".join(odd[:4]) if odd else "", warn=True))
    else:
        items.append(_item("K7", bool(rep.get("still")), os.path.basename(rep.get("still") or "")))
    # 名前を出さないバンドの名前がファイル名に入っていない(12/20 鈴木さん、Yucco Miller)
    from . import rules as _rules
    hid = [x for x in (out, rep.get("preview") or "") if _rules.has_hidden_name(os.path.basename(x))]
    items.append(_item("K14", not hid, "名前を出さないバンドの名前がファイル名にあります: " + os.path.basename(hid[0]) if hid else ""))
    pv = rep.get("preview") or ""
    ok8 = False
    if pv.endswith(".mp4") and os.path.exists(pv):
        p = probe(pv)
        ok8 = abs(float(p.get("duration") or 0) - dur) < 0.5 and p.get("vcodec") == "h264" and p.get("acodec") == "aac"
    items.append(_item("K8", ok8, os.path.basename(pv)))
    # レッスンは横の映像を真ん中に置き、上下に題名・字幕を出す作りなので黒い所があって正しい。縦に切ったライブだけ見る
    if kind == "live" and rep.get("layout") in ("crop", "vertical"):
        bars = [b for b in (_black_bars(out, t) for t in (1.0, dur / 2)) if b]
        big = [b for b in bars if max(b.values()) > 24]
        items.append(_item("K9", not big, "" if not big else f"黒い帯 {big[0]}", warn=(kind == "live")))
    must = [i for i in items if not i["ok"] and not i["warn"]]
    res = {"pass": not must, "items": items, "warn": [i for i in items if not i["ok"] and i["warn"]]}
    # 合格は「確認待ち」へ、不合格は「要直し」へ(確認用 mp4 と点検結果)
    dst = os.path.join(out_root, "確認待ち" if res["pass"] else "要直し")
    os.makedirs(dst, exist_ok=True)
    src = pv if ok8 else out
    # 前の点検でもう一方のフォルダに置いた同じ動画は片付ける(アプリが置いたものだけ)
    other = os.path.join(out_root, "要直し" if res["pass"] else "確認待ち")
    stem = os.path.splitext(os.path.basename(src))[0]
    for n in (os.path.basename(src), stem + "_点検.txt", stem + "_点検.json"):
        try:
            os.remove(os.path.join(other, n))
        except OSError:
            pass
    try:
        target = os.path.join(dst, os.path.basename(src))
        if os.path.exists(target):
            os.remove(target)
        try:
            os.link(src, target)   # 同じディスクなら場所を取らない
        except OSError:
            shutil.copy2(src, target)
        res["placed"] = target
    except OSError as e:
        res["place_error"] = str(e)
    with open(os.path.join(dst, os.path.splitext(os.path.basename(src))[0] + "_点検.txt"), "w") as f:
        f.write(("合格" if res["pass"] else "不合格") + "\n")
        for i in items:
            f.write(f"{'○' if i['ok'] else ('△' if i['warn'] else '×')} {i['id']} {LABEL.get(i['id'], '')} {i['note']}\n")
    # Claude が見るかどうか(12/20 鈴木さん OK の方針。engine/review.py)
    try:
        from . import review
        res["claude"] = review.decide(out_root, kind, rep, res)
    except Exception as e:
        res["claude"] = {"review": True, "reason": f"判定できませんでした({e})"}
    with open(os.path.join(dst, os.path.splitext(os.path.basename(src))[0] + "_点検.txt"), "a") as f:
        f.write(("Claudeの確認: 要 " if res["claude"]["review"] else "Claudeの確認: なし ") + res["claude"]["reason"] + "\n")
    # 鈴木さんへの確認カードに添える文(12/22 点検係)。Claude が見ないで出すときも、点検の結果と元の音との比べを必ず添える
    res["card"] = card_text(res, rep, kind)
    with open(os.path.join(dst, os.path.splitext(os.path.basename(src))[0] + "_確認カード.txt"), "w") as f:
        f.write(res["card"] + "\n")
    # 投稿に使うのは音が元のままの仕上がり(out)。確認用 mp4 は見るだけ(点検係 12/16)
    with open(os.path.join(dst, os.path.splitext(os.path.basename(src))[0] + "_点検.json"), "w") as f:
        json.dump({"pass": res["pass"], "kind": kind, "out": out, "preview": pv, "duration": round(dur, 2),
                   "items": items, "claude": res.get("claude"), "card": res.get("card")}, f, ensure_ascii=False, indent=1)
    return res


LABEL = {"K1": "縦1080x1920", "K2": "59.5秒以内", "K3": "音は音量以外そのまま", "K4": "被り(型の見える範囲)",
         "K5": "0.8秒未満の字幕なし", "K6": "字幕と声が0.3秒以内", "K7": "向き", "K8": "確認用mp4", "K9": "黒い帯なし", "K10": "字幕は直した文", "K11": "行の頭が助詞でない", "K12": "字幕の左右の余裕", "K13": "字幕の抜けなし", "K14": "出さない名前がない"}


def card_text(res, rep, kind):
    """確認カードに添える短い文: 自動点検の全項目と、元の音との比べ。投稿の前の鈴木さんの OK は今までどおり要る"""
    a = rep.get("audio_check") or {}
    if kind == "live":
        snd = ("元の音と比べて、音量以外の違いはありません" if a.get("pass") else "元の音と違いがあります（要直し）") + (
            f"（最大の差 {a['max_diff']:.1e}）" if isinstance(a.get("max_diff"), (int, float)) else "")
    else:
        snd = ("元の音と比べて、音量以外の違いはありません" if a.get("pass") else "元の音と違いがあります（要直し）") + (
            f"（雑音との差 {a['snr_db']}dB）" if a.get("snr_db") is not None else "")
    rows = [f"{'○' if i['ok'] else ('△' if i['warn'] else '×')} {LABEL.get(i['id'], i['id'])}" + (f"：{i['note']}" if i["note"] and not i["ok"] else "")
            for i in res["items"]]
    c = res.get("claude") or {}
    who = ("Claudeも確認します（" + c.get("reason", "") + "）") if c.get("review") else ("Claudeの確認はなし（" + c.get("reason", "") + "）。自動点検だけで出しています")
    return "\n".join(["自動点検 " + ("合格" if res["pass"] else "不合格"), snd, *rows, who, "投稿の前に鈴木さんのOKが要ります"])


def summary_text(res):
    bad = [i for i in res["items"] if not i["ok"]]
    c = res.get("claude")
    tail = (("（Claudeの確認: 要 " if c["review"] else "（Claudeの確認: なし ") + c["reason"] + "）") if c else ""
    if not bad:
        return "自動点検 合格" + tail
    return "自動点検 " + ("合格(注意あり)" if res["pass"] else "不合格") + ": " + "／".join(
        f"{LABEL.get(i['id'], i['id'])} {i['note']}" for i in bad) + tail
