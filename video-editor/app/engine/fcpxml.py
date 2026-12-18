"""Final Cut Pro 用の書き出し(FCPXML 1.9)。

ショート: 映像(元動画の区間)・元の音・BGM・題名・字幕・生徒募集の文を、別々のクリップとして並べる。
  - 映像と元の音は1本の区間クリップ(元ファイルを直接参照。音は加工しない。一律ゲインだけ音量の値で入れる)
  - BGM は下の段に、鳴らす所だけのクリップ(音量の値つき)
  - 題名・字幕・募集は上の段の「ベーシックタイトル」。文字は Final Cut で自由に直せる
  - 字幕は .srt も一緒に書き出す(Final Cut の「キャプションを読み込む」でも使える)
ロング: 1本の素材をジェットカットした区間を並べるだけ(1段)。
"""
import os
import subprocess
import urllib.parse
from fractions import Fraction as Fr
from xml.sax.saxutils import escape, quoteattr

from . import rules
from .common import FFPROBE, probe, xfade_plan
from .textimg import ass_color, font

TITLE_UID = ".../Titles.localized/Bumper:Opener.localized/Basic Title.localized/Basic Title.moti"


def T(x):
    x = Fr(x).limit_denominator(1000000)
    return f"{x.numerator}/{x.denominator}s" if x.denominator != 1 else f"{x.numerator}s"


def url(p):
    return "file://" + urllib.parse.quote(os.path.abspath(p))


def timecode_start(path, fps):
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format_tags=timecode:stream_tags=timecode",
                        "-of", "default=nw=1:nk=1", path], capture_output=True, text=True).stdout.split()
    if not r:
        return Fr(0)
    try:
        hh, mm, ss, ff = [int(v) for v in r[0].replace(";", ":").split(":")]
        nominal = round(fps)
        return Fr(hh * 3600 + mm * 60 + ss) + Fr(ff, nominal)
    except ValueError:
        return Fr(0)


def frame_dur(info):
    fs = info.get("fps_str", "30/1")
    n, d = fs.split("/")
    return Fr(int(d), int(n))


def _rgba(rgb, a=1.0):
    return f"{rgb[0] / 255:.4f} {rgb[1] / 255:.4f} {rgb[2] / 255:.4f} {a}"


class Builder:
    def __init__(self, width, height, fd=Fr(1, 30), name="動画編集"):
        self.W, self.H = width, height
        self.fd = fd
        self.res = []
        self.rid = 1
        self.name = name
        self.fmt = self._id()
        self.res.append(f'<format id="{self.fmt}" frameDuration="{T(self.fd)}" width="{width}" height="{height}" colorSpace="1-1-1 (Rec. 709)"/>')
        self.assets = {}
        self.effect = None

    def _id(self):
        r = f"r{self.rid}"
        self.rid += 1
        return r

    def asset(self, path, audio_only=False):
        if path in self.assets:
            return self.assets[path]
        info = probe(path) if not audio_only else None
        aid = self._id()
        if audio_only:
            import json as _j
            r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration:stream=sample_rate,channels", "-of", "json", path], capture_output=True, text=True)
            j = _j.loads(r.stdout)
            dur = float(j["format"]["duration"])
            st = j["streams"][0]
            self.res.append(f'<asset id="{aid}" name={quoteattr(os.path.splitext(os.path.basename(path))[0])} start="0s" duration="{T(Fr(dur).limit_denominator(48000))}" hasAudio="1" audioSources="1" audioChannels="{st.get("channels", 2)}" audioRate="{st.get("sample_rate", 48000)}"><media-rep kind="original-media" src="{url(path)}"/></asset>')
            self.assets[path] = (aid, Fr(0), None)
        else:
            fd = frame_dur(info)
            vf = self._id()
            self.res.append(f'<format id="{vf}" frameDuration="{T(fd)}" width="{info["width"]}" height="{info["height"]}" colorSpace="1-1-1 (Rec. 709)"/>')
            tc0 = timecode_start(path, info["fps"])
            self.res.append(f'<asset id="{aid}" name={quoteattr(os.path.splitext(os.path.basename(path))[0])} start="{T(tc0)}" duration="{T(Fr(info["duration"]).limit_denominator(48000))}" hasVideo="1" format="{vf}" hasAudio="1" audioSources="1" audioChannels="{info["ch"]}" audioRate="{info["sr"]}"><media-rep kind="original-media" src="{url(path)}"/></asset>')
            self.assets[path] = (aid, tc0, fd)
        return self.assets[path]

    def title_effect(self):
        if not self.effect:
            self.effect = self._id()
            self.res.append(f'<effect id="{self.effect}" name="Basic Title" uid="{TITLE_UID}"/>')
        return self.effect

    def q(self, t):
        """シーケンスのコマにそろえる"""
        return round(Fr(t).limit_denominator(100000) / self.fd) * self.fd

    def write(self, path, spine_xml, duration):
        x = ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n<fcpxml version="1.9">\n <resources>\n  '
             + "\n  ".join(self.res) + '\n </resources>\n <library>\n  <event name=' + quoteattr(self.name) + '>\n   <project name='
             + quoteattr(self.name) + '>\n    <sequence format="' + self.fmt + '" duration="' + T(duration)
             + '" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">\n     <spine>\n'
             + spine_xml + '     </spine>\n    </sequence>\n   </project>\n  </event>\n </library>\n</fcpxml>\n')
        open(path, "w", encoding="utf-8").write(x)
        return path


def _title_xml(b, lane, offset, dur, text, size_ass, color_ass, outline_px, top, ml, mr, name, tsid):
    """ASS と同じ位置・見た目のベーシックタイトル。"""
    W, H = b.W, b.H
    eff = b.title_effect()
    px = font(size_ass).size
    lines = text.split("\n")
    cy = top + len(lines) * size_ass / 2
    cx = ml + (W - ml - mr) / 2
    pos = f"{cx - W / 2:.1f} {H / 2 - cy:.1f}"
    stroke = _rgba(ass_color(color_ass))
    return (f'<title ref="{eff}" lane="{lane}" offset="{T(offset)}" duration="{T(dur)}" name={quoteattr(name)}>'
            f'<param name="Position" key="9999/999166631/999166633/1/100/101" value="{pos}"/>'
            f'<param name="Alignment" key="9999/999166631/999166633/2/354/999169573/401" value="1 (Center)"/>'
            f'<text><text-style ref="{tsid}">{escape(text)}</text-style></text>'
            f'<text-style-def id="{tsid}"><text-style font="Noto Sans JP" fontSize="{px}" fontFace="Black" fontColor="1 1 1 1" '
            f'strokeColor="{stroke}" strokeWidth="{outline_px}" alignment="center" lineSpacing="{size_ass - px:.0f}"/></text-style-def></title>')


def export_short(S, caps, tail, path):
    """S は lesson_short.render() が返した spec(区間・BGMの鳴らす所つき)。"""
    b = Builder(rules.W, rules.H, Fr(1, rules.FPS_SHORT), name=os.path.splitext(os.path.basename(path))[0])
    L = dict(rules.LAYOUT)
    L.update({k: S[k] for k in L if k in S})
    vinfo = probe(S["vsrc"])
    aid, tc0, sfd = b.asset(S["vsrc"])
    voff = float(S.get("voff", 0.0))
    # 映像の置き方: Final Cut の「フィット」から、幅 vw・左上 (vx,vy) になるよう拡大率と位置を決める
    sw, sh = vinfo["width"], vinfo["height"]
    fit = min(rules.W / sw, rules.H / sh)
    want = L["vw"] / sw
    scale = want / fit
    vh = sh * want
    cx = L["vx"] + L["vw"] / 2
    cy = L["vy"] + vh / 2
    posx = (cx - rules.W / 2) / rules.H * 100
    posy = (rules.H / 2 - cy) / rules.H * 100
    gain = float(S.get("src_gain_db") or 0)
    clips = []
    off = Fr(0)
    for a, e, kind in S["_R"]:
        st = round(Fr(a - voff).limit_denominator(100000) / sfd) * sfd + tc0
        d = b.q(e - a)
        clips.append([off, st, d, kind])
        off += d
    total = off
    seq_t = lambda t: b.q(t)

    def parent_of(t):
        for i, (o, s, d, k) in enumerate(clips):
            if o <= t < o + d:
                return i
        return len(clips) - 1

    children = [[] for _ in clips]
    tsn = [0]

    def add(t0, dur, xml_fn):
        i = parent_of(t0)
        o, s, d, k = clips[i]
        children[i].append(xml_fn(s + (t0 - o)))

    # BGM(下の段)
    if S.get("bgm") and S.get("_bgm_spans"):
        bid, _, _ = b.asset(S["bgm"], audio_only=True)
        for s_, e_ in S["_bgm_spans"]:
            t0, t1 = seq_t(s_), seq_t(e_)
            if t1 <= t0:
                continue
            add(t0, t1 - t0, lambda o, t0=t0, t1=t1: (
                f'<asset-clip ref="{bid}" lane="-1" offset="{T(o)}" start="{T(t0)}" duration="{T(t1 - t0)}" name="BGM" audioRole="music">'
                f'<adjust-volume amount="{S.get("bgm_db_used", rules.BGM_DB):+.1f}dB"/></asset-clip>'))

    def title(lane, t0, t1, text, size, color, outline, top, ml, mr, name):
        tsn[0] += 1
        tsid = f"ts{tsn[0]}"
        add(t0, t1 - t0, lambda o: _title_xml(b, lane, o, t1 - t0, text, size, color, outline, top, ml, mr, name, tsid))

    if S.get("title1"):
        title(3, Fr(0), total, S["title1"], L["t1_size"], rules.COLOR_T1, 8, L["t1y"], 60, 60, "題名1")
    if S.get("title2"):
        title(2, Fr(0), total, S["title2"], L["t2_size"], rules.COLOR_T2, 8, L["t2y"], 60, 60, "題名2")
    for t, e, tx in caps:
        t0, t1 = seq_t(t), seq_t(e)
        if t1 > t0:
            title(1, t0, t1, tx, L["cap_size"], rules.COLOR_CAP, 9, L["capy"], 55, 185, "字幕")
    if tail:
        t0 = seq_t(float(total) - tail)
        from .lesson_short import split_promo, promo_rest_dy
        head, rest = split_promo(S.get("promo", rules.PROMO_TEXT))
        title(1, t0, total, head, L["promo_head_size"], rules.COLOR_CAP, 9, L["promo_y"], 55, 185, "生徒募集")
        if rest:
            title(4, t0, total, rest, L["promo_size"], rules.COLOR_CAP, 7, L["promo_y"] + promo_rest_dy(L), 55, 185, "生徒募集2")

    sp = ""
    xplan = S.get("_xfade") or [[False, False, 0, 0] for _ in clips]
    for (o, s, d, kind), ch, pl in zip(clips, children, xplan):
        xa, vol = _xfade_xml(pl, s, d, sfd, gain)
        sp += (f'      <asset-clip ref="{aid}" offset="{T(o)}" start="{T(s)}" duration="{T(d)}"{xa} name="{"演奏" if kind == "play" else "話"}" tcFormat="NDF" audioRole="dialogue">'
               f'<adjust-conform type="fit"/><adjust-transform position="{posx:.4f} {posy:.4f}" scale="{scale:.5f} {scale:.5f}"/>{vol}'
               + "".join(ch) + "</asset-clip>\n")
    b.write(path, sp, total)
    # 字幕の srt
    srt = os.path.splitext(path)[0] + ".srt"
    with open(srt, "w", encoding="utf-8") as f:
        for i, (t, e, tx) in enumerate(caps, 1):
            f.write(f"{i}\n{_srt_t(t)} --> {_srt_t(e)}\n{tx}\n\n")
    return path


def _srt_t(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def _xfade_xml(pl, st, d, sfd, gain_db=0.0):
    """話のつなぎ目のクロスフェード(12/17 鈴木さんの Final Cut の使い方と同じ形):
    音だけ前後へ 0.05秒伸ばし(audioStart/audioDuration)、0.1秒の S字(easeInOut)でフェード。戻り値 (属性, adjust-volume)"""
    fi, fo, eh, et = pl
    if not (fi or fo):
        return "", (f'<adjust-volume amount="{gain_db:+.2f}dB"/>' if gain_db else "")
    q = lambda t: Fr(t).limit_denominator(100000)   # 音はコマに合わせず秒ちょうど(鈴木さんのファイルは片側0.05秒ちょうど。12/17)
    attrs = ""
    if eh or et:
        attrs = f' audioStart="{T(st - q(eh))}" audioDuration="{T(d + q(eh) + q(et))}"'
    fd = T(q(rules.XFADE))
    inner = (f'<fadeIn type="easeInOut" duration="{fd}"/>' if fi else "") + (f'<fadeOut type="easeInOut" duration="{fd}"/>' if fo else "")
    amt = f' amount="{gain_db:+.2f}dB"' if gain_db else ""
    return attrs, f'<adjust-volume{amt}><param name="amount">{inner}</param></adjust-volume>'


def export_cuts(src, ranges, path, name=None, markers=(), titles=(), audio=None, voff=0.0, gains=None):
    """1本の素材の区間 [[s,e],...] を並べた1段のタイムライン(ロングのジェットカット用)。
    markers = [(元の秒, 名前)] はその位置のクリップに印(マーカー)を付ける(冒頭のあいさつのテイクなど)。
    titles = [(元の秒, 秒数, 文字)] はその位置にテロップを付ける。
    audio = 別撮りの録音。ranges と markers/titles は録音の秒、映像はカメラ(録音の秒 - voff)を使い、音は録音だけを鳴らす(12/17)。
    gains = 区間ごとの音量(dB)。話と演奏の場面ごとに一律の音量をそろえるとき(12/18)。"""
    info = probe(src)
    b = Builder(info["width"], info["height"], frame_dur(info), name=name or os.path.splitext(os.path.basename(path))[0])
    aid, tc0, sfd = b.asset(src)
    rid = b.asset(audio, audio_only=True)[0] if audio else None
    adur = None
    if audio:
        r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", audio], capture_output=True, text=True)
        adur = float(r.stdout.strip() or 0) or None
    sp = ""
    off = Fr(0)
    n = 0
    plan = xfade_plan([[a, e, "talk"] for a, e in ranges], adur if audio else info.get("duration"))
    q = lambda t: Fr(t).limit_denominator(100000)   # 音はコマに合わせず秒ちょうど(鈴木さんのファイルは片側0.05秒ちょうど。12/17)
    tsn = 0
    gains = list(gains) if gains else [0.0] * len(ranges)
    for (a, e), pl, g in zip(ranges, plan, gains):
        st = q(a - voff)          # カメラの秒
        en = q(e - voff)
        d = en - st
        if d <= 0 or st < 0:
            continue
        mk = [(t, v) for t, v in markers if a <= t < e]
        tl = [(t, sec, tx) for t, sec, tx in titles if a <= t < e]
        inner = ""
        if audio:   # 音は録音を下の段に。カメラの音は鳴らさない
            xa, xv = _xfade_xml(pl, q(a), d, sfd, g)
            inner += (f'<adjust-volume amount="-96dB"/>'
                      f'<asset-clip ref="{rid}" lane="-1" offset="{T(st + tc0)}" start="{T(q(a))}" duration="{T(d)}"{xa} name="録音" audioRole="dialogue">{xv}</asset-clip>')
            xa = ""
        else:
            xa, xv = _xfade_xml(pl, st + tc0, d, sfd, g)
            inner += xv
        for t, sec, tx in tl:
            tsn += 1
            inner += _title_xml(b, 1, q(t - voff) + tc0, q(sec), tx, 64, "&H00000000", 6, int(b.H * 0.74), 80, int(b.W * 0.45), "名前", f"tsn{tsn}")
        mk = [(t - voff, v) for t, v in mk]
        head = f'      <asset-clip ref="{aid}" offset="{T(off)}" start="{T(st + tc0)}" duration="{T(d)}"{xa} name={quoteattr(os.path.basename(src))} tcFormat="NDF" audioRole="dialogue"'
        xv = inner
        if mk or xv:
            sp += head + ">" + xv + "\n" + "".join(
                f'        <marker start="{T(round(Fr(t).limit_denominator(100000) / sfd) * sfd + tc0)}" duration="{T(sfd)}" value={quoteattr(v)}/>\n'
                for t, v in mk) + "      </asset-clip>\n"
        else:
            sp += head + "/>\n"
        off += d
        n += 1
    b.write(path, sp, off)
    return n, float(off)
