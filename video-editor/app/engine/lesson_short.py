"""レッスン切り抜きのショートを作る(これまでの new_short.py の作りをそのまま受け継ぐ)。

指示書(spec)の形はこれまでと同じ。AI が書いた spec.json もそのまま使える。
 vsrc 映像 / voff (vsrc の0秒が元動画の何秒か) / asrc 元動画(音)
 ranges [[s,e]] または [[s,e,"talk"|"play"]] 元動画の秒、出す順
 caps   [{"t":出力秒,"e":..,"text":..}] または これまでの [{"s":元秒,"r":区間,"text":..}]
 title1, title2, promo, promo_tail, bgm, bgm_db, bgm_off [[元秒a,元秒b]], src_gain_db, auto_gain
 vx, vy, vw, t1y, t2y, capy, t2_size, cap_size, out
音は元動画のサンプルをそのままつなぐ(PCM 24bit .mov)。BGM は足すだけで、演奏中は消す。
"""
import re
import json
import os
import shutil
import subprocess
import tempfile

import numpy as np

from . import rules
from .checks import safe_check, verify_lesson
from .common import (FFMPEG, FONTS, EditError, has_libass, load_pcm, loudness, probe, run, xfade_plan, xfade_join)
from .textimg import ass_color, make_png

FPS = rules.FPS_SHORT
W, H = rules.W, rules.H


def assts(t):
    t = max(0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def continuous_play(seg, sr):
    """ドラムを続けて演奏しているか。3秒未満、または音の鳴っている時間が7割未満なら「短い音」とみなす。"""
    if len(seg) < rules.BGM_PLAY_MIN * sr:
        return False
    x = np.abs(seg).max(axis=1) if seg.ndim > 1 else np.abs(seg)
    hop = int(sr * 0.1)
    n = len(x) // hop
    if n == 0:
        return False
    env = x[:n * hop].reshape(n, hop).max(axis=1)
    thr = max(float(np.percentile(env, 95)) * 10 ** (-30 / 20), 1e-4)
    # 0.5秒より長い無音があれば、続けて演奏しているとは言わない
    quiet = env < thr
    run = best = 0
    for q in quiet:
        run = run + 1 if q else 0
        best = max(best, run)
    return float((~quiet).mean()) >= rules.BGM_PLAY_ACTIVE and best * 0.1 <= 0.5


def normalize(S):
    """spec を整える(区間をコマにそろえ、種類・出力の時刻を決める)。"""
    R = []
    for r in S["ranges"]:
        a, b = round(float(r[0]) * FPS) / FPS, round(float(r[1]) * FPS) / FPS
        kind = r[2] if len(r) > 2 and r[2] in ("talk", "play") else "talk"
        R.append([a, b, kind])
    st = [0.0]
    for a, b, _ in R:
        st.append(st[-1] + b - a)
    S["_R"], S["_st"], S["_dur"] = R, st, st[-1]
    off = [list(x) for x in S.get("bgm_off", [])] + [[a, b] for a, b, k in R if k == "play"]
    S["_bgm_off"] = off
    return S


def split_promo(text):
    """生徒募集の文を、大きく出す1行目と残りに分ける。"""
    lines = text.replace("\\N", "\n").split("\n")
    return lines[0], "\n".join(lines[1:])


def promo_rest_dy(L):
    """2行目からを、1行目の下に少し間をあけて置く。"""
    return int(L["promo_head_size"] + 4)


def promo_tail(S, caps=None):
    """生徒募集の文を出す秒数(12/16 動画編集プロフェッショナルの決まり)。
    ①基準は終わりの5秒前。基準より後に始まる字幕は出さない。
    ②基準で出ている字幕は、基準まで2秒以上見えるならそこで切る。足りなければその字幕は出さず、その頭から生徒募集。
    ③決めた出し始めの直前が字幕のない演奏なら、その演奏の頭まで前に伸ばす(演奏の中に出し始めがある時も)。"""
    if not S.get("promo", rules.PROMO_TEXT):
        return 0
    R, st, dur = S["_R"], S["_st"], S["_dur"]
    if S.get("promo_at") is not None:   # 確認係が秒を決めた時はそのとおり(例: 07は24.95から最後まで)
        return max(0.0, dur - float(S["promo_at"]))
    start = max(0.0, dur - float(S.get("promo_tail", rules.PROMO_TAIL)))
    for c in caps or []:
        if c[0] < start < (c[1] if c[1] is not None else dur):
            if start - c[0] < 2.0:
                start = c[0]
            break
    if S.get("promo_from_play", True):
        # 出し始めの直前(または出し始めの所)の区間
        k = None
        for idx in range(len(R)):
            if st[idx] - 1e-3 <= start - 1e-3 < st[idx + 1] - 1e-3:
                k = idx
                break
        if k is not None and R[k][2] != "play" and abs(start - st[k]) < 1e-3 and k > 0:
            k = k - 1   # ちょうど区間の頭なら、その前の区間を見る
        if k is not None and R[k][2] == "play":
            while k > 0 and R[k - 1][2] == "play":
                k -= 1
            covered = any(c[0] < start - 1e-3 and (c[1] or dur) > st[k] + 1e-3 and c[0] >= st[k] - 1e-3 for c in caps or [])
            if not covered:
                start = min(start, st[k])
    return min(dur - start, dur)


def caption_times(S):
    R, st, dur = S["_R"], S["_st"], S["_dur"]
    caps = []
    last_r, last_t = 0, -1
    for c in S.get("caps", []):
        if "t" in c:
            caps.append([float(c["t"]), c.get("e"), c.get("text", "")])
            last_t = float(c["t"])
            continue
        if "r" in c:
            r = c["r"]
        else:
            r = None
            for i in range(last_r, len(R)):
                if R[i][0] - 0.05 <= c["s"] <= R[i][1] + 0.02 and (i > last_r or st[i] + c["s"] - R[i][0] >= last_t - 0.01):
                    r = i
                    break
            if r is None:
                raise EditError(f"字幕の位置が区間の外です: {c}")
        t = st[r] + min(max(c["s"] - R[r][0], 0), R[r][1] - R[r][0])
        e = None
        if "e" in c:
            e = st[r] + min(c["e"] - R[r][0], R[r][1] - R[r][0])
        caps.append([t, e, c.get("text", "")])
        last_r, last_t = r, t
    caps.sort(key=lambda c: c[0])
    from .captions import fix_text
    for c in caps:
        c[2] = cap_wrap(fix_text(c[2]))   # 表記の直し(「ボー」→「ボウ」など)、入らない行は折り返す(12/18)
    for i, c in enumerate(caps):
        nxt = caps[i + 1][0] if i + 1 < len(caps) else dur
        c[1] = min(c[1] if c[1] is not None else nxt, nxt)
    caps = [c for c in caps if c[2] and c[1] > c[0]]
    tail = promo_tail(S, caps)
    for c in caps:
        c[1] = min(c[1], dur - tail)   # 生徒募集が出てからはセリフの字幕を出さない(12/16 鈴木さん)
    caps = no_flash([c for c in caps if c[1] > c[0] + 1e-3], dur - tail, plays=_play_spans(S))
    return caps, tail


FILLER_CAP = re.compile(r"^(みたいな|みたいに|例えば|えー+|あの+|まあ|で|それで|なんか|ね|はい)[、。…]*$")


def _play_spans(S):
    R, st = S["_R"], S["_st"]
    return [(st[k], st[k + 1]) for k, r in enumerate(R) if r[2] == "play"]


def no_flash(caps, limit, min_show=None, plays=()):
    """一瞬だけ映る字幕を作らない(12/16 鈴木さん「一瞬だけ映る字幕なくして」、動画編集プロフェッショナルの決まり)。
    違う文を1枚につなげない。1.2秒に足りない字幕は
    ①次の字幕まで間があればそこまで伸ばす(次が演奏ならその上に伸ばして1.5秒見せる)
    ②次が別の字幕で、短い方が相づち・つなぎ言葉(みたいな、例えば、えー)なら、その文字を消して次の字幕をその頭から出す
    ③どちらでもなければそのまま残し、report の cap_ask に入れて人に聞く。"""
    m = rules.CAP_MIN_SHOW if min_show is None else min_show
    caps = [list(c) for c in caps]
    ask = []
    out = []
    i = 0
    while i < len(caps):
        c = caps[i]
        if c[1] - c[0] >= m - 1e-3:
            out.append(c)
            i += 1
            continue
        nxt = caps[i + 1][0] if i + 1 < len(caps) else limit
        room = min(nxt, limit)
        over_play = any(a - 0.05 <= c[1] < b for a, b in plays)
        want = 1.5 if over_play else m
        if room - c[0] >= m - 1e-3:
            c[1] = max(c[1], min(room, c[0] + want))
            out.append(c)
        elif nxt >= limit - 1e-3 and limit - c[0] < m - 1e-3:
            ask.append(c[2].replace("\n", "") + "（生徒募集で切れて短くなるので外しました）")   # 12/17 R2
        elif i + 1 < len(caps) and FILLER_CAP.match(c[2].replace("\n", "").replace("\\N", "").strip()):
            caps[i + 1][0] = c[0]     # つなぎ言葉は消して、次の字幕をその頭から
        else:
            ask.append(c[2])
            out.append(c)
        i += 1
    no_flash.ask = ask
    return out


no_flash.ask = []


def _join(a, b):
    """2枚の字幕を1枚(2行まで)にまとめる。収まらなければ None。"""
    from .captions import _pack, phrases
    t = a.replace("\n", "") + b.replace("\n", "")
    pk = _pack(phrases(t))
    if len(pk) == 1:
        return pk[0][1]
    a1, b1 = a.replace("\n", ""), b.replace("\n", "")
    if len(a1) <= rules.CAP_LINE + 2 and len(b1) <= rules.CAP_LINE + 2:
        return a1 + "\n" + b1
    return None


def build_audio(S, log):
    R = S["_R"]
    asrc = S["asrc"]
    info = probe(asrc)
    SR, ch = info["sr"], info["ch"]
    x = load_pcm(asrc, ch=ch)
    parts, rj, pos = [], [], 0
    for a, b, k in R:
        k0 = int(round(a * SR))
        n = int(round((b - a) * SR))
        seg = x[k0:k0 + n]
        if len(seg) < n:
            raise EditError(f"区間 {a:.2f}〜{b:.2f}秒 が元動画の長さを超えています")
        parts.append(seg)
        rj.append({"out": [pos / SR, (pos + n) / SR], "src": [a, b], "src_sample": [k0, k0 + n], "kind": k})
        pos += n
    # 話のつなぎ目だけ Final Cut と同じ 0.1秒の S字クロスフェード(12/17 鈴木さんの編集。音の決まりの例外はこれだけ)
    xplan = xfade_plan(R, len(x) / SR) if S.get("xfade", True) else [[False, False, 0, 0] for _ in R]
    S["_xfade"] = xplan
    ref = xfade_join(x, R, SR, xplan)
    # 音量: 小さいときだけ全体を一律に上げる(ルールの例外)。手で指定があればそれを使う
    SG = S.get("src_gain_db")
    lufs, tp = loudness(ref, SR)
    if SG is None and S.get("auto_gain", True):
        SG = rules.uniform_gain_db(lufs, tp)
    SG = float(SG or 0)
    log(f"  元の音量 {lufs:.1f} LUFS / ピーク {tp:.1f} dB → 一律 {SG:+.1f} dB")
    if SG:
        ref = (ref * 10 ** (SG / 20)).astype(np.float32)
    mix = ref.copy()
    bg = None
    bgm_db = float(S.get("bgm_db", rules.BGM_DB))
    if S.get("bgm"):
        b = load_pcm(S["bgm"], sr=SR, ch=ch)
        if len(b) < len(ref):
            reps = int(np.ceil(len(ref) / max(1, len(b))))
            b = np.tile(b, (reps, 1))
        b = b[:len(ref)].astype(np.float32)
        gate = np.ones(len(ref), np.float32)
        kept_short = []
        for (a, b_, _), r in zip(R, rj):
            if S.get("bgm_always"):   # 指示書で「最初から最後まで流す」
                break
            for oa, ob in S["_bgm_off"]:
                u, v = max(a, oa), min(b_, ob)
                if v > u:
                    i0, i1 = int(r["out"][0] * SR + (u - a) * SR), int(r["out"][0] * SR + (v - a) * SR)
                    # BGM を消すのは、本当にドラムを続けて演奏している所だけ。
                    # 短い音・口ドラム・ぽつぽつ鳴らす所では切らない(12/16 鈴木さん「13 17秒・28秒でBGM止まるのやめて」)
                    if not continuous_play(ref[i0:i1], SR):
                        kept_short.append([round(i0 / SR, 2), round(i1 / SR, 2)])
                        continue
                    gate[i0:i1] = 0
        if kept_short:
            log(f"  短い音・口ドラムなので BGM を流したままにした所: {kept_short}")
        S["_bgm_kept_short"] = kept_short
        on = np.flatnonzero(np.diff(np.concatenate([[0], gate, [0]])))
        for s_, e_ in zip(on[::2], on[1::2]):
            if e_ - s_ < rules.BGM_MIN_GAP * SR and s_ > 0 and e_ < len(gate):
                gate[s_:e_] = 0
        # 合わせて割れるなら BGM のほうを下げる(声・演奏はさわらない)
        speak = float(np.abs(ref).max())
        while True:
            bg = (b * gate[:, None] * 10 ** (bgm_db / 20)).astype(np.float32)
            mix = ref + bg
            if float(np.abs(mix).max()) < max(1.0, speak + 0.01) or bgm_db < -40:
                break
            bgm_db -= 1.0
        S["bgm_db_used"] = bgm_db
        on = np.flatnonzero(np.diff(np.concatenate([[0], gate, [0]])))
        S["_bgm_spans"] = [[round(s_ / SR, 4), round(e_ / SR, 4)] for s_, e_ in zip(on[::2], on[1::2])]
        log(f"  BGM {bgm_db:.1f} dB（演奏中は消す）")
    peak = float(np.abs(mix).max())
    if peak > 1.0 and peak > float(np.abs(ref).max()) + 0.01:
        raise EditError("BGM を足すと音が割れます。BGM を小さくしてください。")
    return dict(SR=SR, ch=ch, mix=mix, bg=bg, rj=rj, SG=SG, lufs=lufs, tp=tp, peak=peak)


def cap_fit_size(tx, base):
    """字幕の1行が見える範囲(左右の余白の内側)からはみ出さない文字の大きさ。
    基準の大きさで全角12文字まで入る。長い行だけ小さくする(12/16 HC「そのハイハットなんですけど」がはみ出た)。"""
    w = max((_cap_w(x) for x in tx.split("\n")), default=0)
    fs = base if w <= rules.CAP_FIT_CHARS else int(base * rules.CAP_FIT_CHARS / w)
    return max(fs, min(base, rules.CAP_MIN_SIZE))   # 小さくしすぎない(12/18 鈴木さん。入らない行は cap_wrap で折り返す)


def _cap_w(line):
    return sum(0.5 if ord(ch) < 0x2E80 else 1.0 for ch in line)


_NO_HEAD = "はがをへにでとものやねよっゃゅょァィゥェォャュョー、。！？…）」"


def _kind(ch):
    o = ord(ch)
    if 0x3040 <= o <= 0x309F:
        return "hira"
    if 0x30A0 <= o <= 0x30FF:
        return "kata"
    if 0x4E00 <= o <= 0x9FFF:
        return "kanji"
    return "other"


def cap_wrap(tx, base=None):
    """最小の大きさでも横幅(x72〜880)に入らない行を、真ん中に近い切れ目で2行に折る。助詞や小さい字で行を始めない(L18)。"""
    base = base or rules.LAYOUT["cap_size"]
    lim = rules.CAP_FIT_CHARS * base / min(base, rules.CAP_MIN_SIZE)
    out = []
    for line in tx.split("\n"):
        while _cap_w(line) > lim and len(line) > 1:
            half = _cap_w(line) / 2
            best, acc = None, 0.0
            for k in range(1, len(line)):
                acc += _cap_w(line[k - 1])
                if acc > lim:
                    break
                if line[k] in _NO_HEAD:
                    continue
                a, b = _kind(line[k - 1]), _kind(line[k])
                sc = abs(acc - half) - (4 if line[k - 1] in "、。！？" else 0)
                if a == b and a in ("kata", "kanji"):
                    sc += 5          # 言葉の途中(ハイハ|ット、取り|やすい の「取」など)では切らない
                elif a == b == "hira":
                    sc += 2 if line[k - 1] in "はがをにでともへ" else 4
                elif a == "kata" and b == "hira":
                    sc += 1          # ハイハット|なんですけど は自然だが、少し控えめに
                elif a == "hira" and b in ("kanji", "kata") and line[k - 1] in "はがをにでともへのて":
                    sc -= 2          # 助詞のあと、次の言葉の頭で切る
                if best is None or sc < best[0]:
                    best = (sc, k)
            k = best[1] if best else max(1, int(len(line) / 2))
            out.append(line[:k])
            line = line[k:]
        out.append(line)
    return "\n".join(out)


def write_ass(path, S, caps, tail):
    L = dict(rules.LAYOUT)
    L.update({k: S[k] for k in L if k in S})
    st = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 2", "",
          "[V4+ Styles]",
          "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
          f"Style: T1,Noto Sans JP Black,{L['t1_size']},&H00FFFFFF,&H00FFFFFF,{rules.COLOR_T1},&H00000000,0,0,0,0,100,100,0,0,1,8,0,8,60,60,{L['t1y']},1",
          f"Style: T2,Noto Sans JP Black,{L['t2_size']},&H00FFFFFF,&H00FFFFFF,{rules.COLOR_T2},&H00000000,0,0,0,0,100,100,0,0,1,8,0,8,60,60,{L['t2y']},1",
          f"Style: Cap,Noto Sans JP Black,{L['cap_size']},&H00FFFFFF,&H00FFFFFF,{rules.COLOR_CAP},&H00000000,0,0,0,0,100,100,0,0,1,9,0,8,55,185,{L['capy']},1",
          f"Style: PromoHead,Noto Sans JP Black,{L['promo_head_size']},&H00FFFFFF,&H00FFFFFF,{rules.COLOR_CAP},&H00000000,0,0,0,0,100,100,0,0,1,9,0,8,55,185,{L['promo_y']},1",
          f"Style: Promo,Noto Sans JP Black,{L['promo_size']},&H00FFFFFF,&H00FFFFFF,{rules.COLOR_CAP},&H00000000,0,0,0,0,100,100,0,0,1,7,0,8,55,185,{L['capy']},1",
          "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    dur = S["_dur"]
    nl = "\\N"
    if S.get("title1"):
        st.append(f"Dialogue: 1,{assts(0)},{assts(dur)},T1,,0,0,0,,{S['title1']}")
    if S.get("title2"):
        st.append(f"Dialogue: 1,{assts(0)},{assts(dur)},T2,,0,0,0,,{S['title2']}")
    promo = S.get("promo", rules.PROMO_TEXT)
    if tail:
        head, rest = split_promo(promo)
        st.append(f"Dialogue: 2,{assts(dur - tail)},{assts(dur)},PromoHead,,0,0,0,,{head}")
        if rest:
            st.append(f"Dialogue: 2,{assts(dur - tail)},{assts(dur)},Promo,,0,0,{L['promo_y'] + promo_rest_dy(L)},,{rest.replace(chr(10), nl)}")
    for t, e, tx in caps:
        fs = cap_fit_size(tx, L["cap_size"])
        ov = "" if fs == L["cap_size"] else "{\\fs%d}" % fs
        st.append(f"Dialogue: 0,{assts(t)},{assts(e)},Cap,,0,0,0,,{ov}{tx.replace(chr(10), nl)}")
    open(path, "w", encoding="utf-8").write("\n".join(st) + "\n")
    return L


def _overlay_pngs(td, S, caps, tail, L):
    """libass が無いとき: 文字を絵にして重ねる。"""
    dur = S["_dur"]
    pngs = []
    base = []
    if S.get("title1"):
        base.append(dict(text=S["title1"], size_ass=L["t1_size"], outline_color=ass_color(rules.COLOR_T1), outline_px=8, top=L["t1y"], margin_l=60, margin_r=60))
    if S.get("title2"):
        base.append(dict(text=S["title2"], size_ass=L["t2_size"], outline_color=ass_color(rules.COLOR_T2), outline_px=8, top=L["t2y"], margin_l=60, margin_r=60))
    if base:
        pngs.append((make_png(os.path.join(td, "titles.png"), base), 0, dur))
    for i, (t, e, tx) in enumerate(caps):
        p = make_png(os.path.join(td, f"c{i:03d}.png"), [dict(text=tx, size_ass=cap_fit_size(tx, L["cap_size"]), outline_color=ass_color(rules.COLOR_CAP), outline_px=9, top=L["capy"], margin_l=55, margin_r=185)])
        pngs.append((p, t, e))
    if tail:
        head, rest = split_promo(S.get("promo", rules.PROMO_TEXT))
        it = [dict(text=head, size_ass=L["promo_head_size"], outline_color=ass_color(rules.COLOR_CAP), outline_px=9, top=L["promo_y"], margin_l=55, margin_r=185)]
        if rest:
            it.append(dict(text=rest, size_ass=L["promo_size"], outline_color=ass_color(rules.COLOR_CAP), outline_px=7, top=L["promo_y"] + promo_rest_dy(L), margin_l=55, margin_r=185))
        p = make_png(os.path.join(td, "promo.png"), it)
        pngs.append((p, dur - tail, dur))
    return pngs


def render(S, log=print, progress=None):
    S = normalize(dict(S))
    dur = S["_dur"]
    if dur > rules.MAX_SHORT:
        raise EditError(f"長さが {dur:.1f}秒 あります。ショートは {rules.MAX_SHORT:.0f}秒 までにしてください。")
    out = S["out"]
    base = out[:-4]
    os.makedirs(os.path.dirname(out), exist_ok=True)
    log("音をつないでいます（元の音のまま）")
    A = build_audio(S, log)
    A["mix"].astype(np.float32).tofile(base + ".mix.f32")
    if A["bg"] is not None:
        A["bg"].tofile(base + ".bgm.f32")
    json.dump({"src_gain_db": A["SG"], "sr": A["SR"], "ch": A["ch"], "ranges": A["rj"], "bgm_db": S.get("bgm_db_used"),
               "bgm_off": S["_bgm_off"], "peak": A["peak"], "src": S["asrc"], "xfade": S.get("_xfade")},
              open(base + ".audio.json", "w"), ensure_ascii=False, indent=1)
    caps, tail = caption_times(S)
    cap_ask = list(no_flash.ask)   # 短いまま残した字幕(人に聞く)
    if progress:
        progress(0.2)
    td = tempfile.mkdtemp(prefix="ve_")
    try:
        ass = base + ".ass"
        L = write_ass(ass, S, caps, tail)
        voff = float(S.get("voff", 0.0))
        fc, lab = "", ""
        for i, (a, b, _) in enumerate(S["_R"]):
            fc += f"[0:v]trim=start={a - voff - 0.5 / FPS:.5f}:end={b - voff - 0.5 / FPS:.5f},setpts=PTS-STARTPTS[v{i}];"
            lab += f"[v{i}]"
        vx, vy, vw = L["vx"], L["vy"], L["vw"]
        fc += f"{lab}concat=n={len(S['_R'])}:v=1:a=0,scale={vw}:-2:flags=lanczos,pad={W}:{H}:{vx}:{vy}:black,setsar=1,fps={FPS}"
        inputs = ["-i", S["vsrc"], "-f", "f32le", "-ar", str(A["SR"]), "-ac", str(A["ch"]), "-i", base + ".mix.f32"]
        if has_libass():
            fd = FONTS.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
            af = ass.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
            fc += f",ass='{af}':fontsdir='{fd}',format=yuv420p[vo]"
        else:
            pngs = _overlay_pngs(td, S, caps, tail, L)
            fc += "[b0];"
            cur = "b0"
            for i, (p, t, e) in enumerate(pngs):
                inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.3f}", "-i", p]
                nxt = f"b{i + 1}"
                fc += f"[{cur}][{i + 2}:v]overlay=0:0:enable='between(t,{t:.3f},{e - 0.001:.3f})'[{nxt}];"
                cur = nxt
            fc += f"[{cur}]format=yuv420p[vo]"
        log("映像を書き出しています")
        cmd = [FFMPEG, "-y", "-v", "error"] + inputs + ["-filter_complex", fc, "-map", "[vo]", "-map", "1:a:0", "-t", f"{dur:.4f}",
               "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-profile:v", "high", "-colorspace", "bt709",
               "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "pcm_s24le", "-movflags", "+faststart", out]
        run(cmd)
    finally:
        shutil.rmtree(td, ignore_errors=True)
    if progress:
        progress(0.8)
    json.dump([[round(t, 2), round(e, 2), tx] for t, e, tx in caps], open(base + ".caps.json", "w"), ensure_ascii=False, indent=0)
    log("確かめています（音の照合・被りチェック）")
    v = verify_lesson(out)
    sc = safe_check(out, [min(dur - 0.2, t) for t in (1, 5, 10, 20, 30, 40, 50, dur - 2)])
    for p in (base + ".mix.f32",):
        try:
            os.remove(p)
        except OSError:
            pass
    report = {"out": out, "duration": round(dur, 2), "pieces": len(S["_R"]), "captions": len(caps), "cap_ask": cap_ask,
              "loudness_before": round(A["lufs"], 1), "gain_db": A["SG"], "bgm_db": S.get("bgm_db_used"),
              "audio_check": v, "safe_check": sc, "ok": bool(v["pass"] and sc["pass"])}
    # 鈴木さんの好みを全部確かめる(一度出た直しを二度言わせない)
    from . import prefs
    report["prefs"] = prefs.summary(prefs.check_lesson(S, caps, tail, report))
    report["ok"] = report["ok"] and report["prefs"]["all_ok"]
    json.dump(report, open(base + ".report.json", "w"), ensure_ascii=False, indent=1)
    spec_out = {k: v_ for k, v_ in S.items() if not k.startswith("_")}
    json.dump(spec_out, open(base + ".spec.json", "w"), ensure_ascii=False, indent=1)
    return report, S, caps, tail
