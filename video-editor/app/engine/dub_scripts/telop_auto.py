# 画面の日本語の文字（テロップ）を自動で見つけ、出る・消える時刻と位置・見た目を測って一覧にする。
# usage: python3 telop_auto.py scan  <元動画> <作業フォルダ> <ffmpeg> <ocr>   -> work/telop_list.tsv（cn は空）
#        python3 telop_auto.py build <元動画> <作業フォルダ> <ffmpeg>          -> work/telop/auto_fc.txt, auto.ass
# 一覧の cn 列（中国語）は Claude が埋める。日本語の行は必ず訳す。英語だけの行は、cn を書けば横に中国語を足し、空なら何もしない。
import sys, os, re, subprocess, tempfile, shutil, difflib, statistics, json
import numpy as np
from PIL import Image

JP = re.compile(r'[぀-ヿ一-鿿]')
KANA = re.compile(r'[぀-ヿ]')
COLS = ['id', 'start', 'end', 'kind', 'style', 'x', 'y', 'w', 'h', 'fs', 'color', 'group', 'ja', 'cn']


def probe(ff, v):
    r = subprocess.run([ff, '-i', v], capture_output=True, text=True).stderr
    m = re.search(r'Video:.*?(\d{3,5})x(\d{3,5})', r)
    d = re.search(r'Duration: (\d+):(\d+):([\d.]+)', r)
    return int(m[1]), int(m[2]), int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3])


def grab(ff, v, t, w=480, crop=None, gray=True):
    """t 秒のコマを取り出す（crop は元の解像度での x,y,w,h）"""
    vf = []
    if crop:
        x, y, cw, ch = crop
        vf.append(f'crop={cw}:{ch}:{x}:{y}')
    if w:
        vf.append(f'scale={w}:-2')
    vf.append('format=gray' if gray else 'format=rgb24')
    r = subprocess.run([ff, '-v', 'error', '-ss', f'{max(0, t):.3f}', '-i', v, '-frames:v', '1', '-vf', ','.join(vf),
                        '-f', 'image2pipe', '-vcodec', 'png', '-'], capture_output=True)
    if not r.stdout:
        return None
    from io import BytesIO
    return np.asarray(Image.open(BytesIO(r.stdout)).convert('L' if gray else 'RGB')).astype(np.float32)


def grab_seq(ff, v, t0, t1, fps, crop=None, w=None):
    """t0〜t1 を fps で連続して取り出す（灰色）。戻り値 [(t, 配列)]"""
    tmp = tempfile.mkdtemp()
    try:
        vf = []
        if crop:
            x, y, cw, ch = crop
            vf.append(f'crop={cw}:{ch}:{x}:{y}')
        if w:
            vf.append(f'scale={w}:-2')
        vf += [f'fps={fps}', 'format=gray']
        subprocess.run([ff, '-v', 'error', '-ss', f'{max(0, t0):.3f}', '-i', v, '-t', f'{t1 - max(0, t0):.3f}',
                        '-vf', ','.join(vf), tmp + '/%05d.png'], check=True)
        fs = sorted(os.listdir(tmp))
        return [(max(0, t0) + i / fps, np.asarray(Image.open(os.path.join(tmp, f))).astype(np.float32)) for i, f in enumerate(fs)]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------- 1. 読み取り ----------
def _ocr_dir(ocr, tmp, fps, box=(0, 0, 1, 1)):
    """tmp のコマを読み取り、box（コマの中の位置）を全体の位置に直して返す"""
    bx, by, bw, bh = box; rows = []
    fs = sorted(f for f in os.listdir(tmp) if f.endswith('.jpg'))
    for i in range(0, len(fs), 200):
        r = subprocess.run([ocr] + [os.path.join(tmp, f) for f in fs[i:i + 200]], capture_output=True, text=True)
        for ln in r.stdout.splitlines():
            c = ln.split('\t')
            if len(c) < 3:
                continue
            n = int(os.path.basename(c[0])[:-4]); x, y, w, h = (float(z) for z in c[1].split())
            rows.append(((n - 1) / fps, [bx + x * bw, by + y * bh, w * bw, h * bh], c[2]))
    return rows


# 小さい文字は全体を縮めると読み落とすので、4つに分けた所も原寸で読む
TILES = [(0, 0, .55, .55), (.45, 0, .55, .55), (0, .45, .55, .55), (.45, .45, .55, .55)]


def scan_ocr(ff, ocr, v, fps=2, tile_fps=1, log=print):
    W, H, _ = probe(ff, v)
    rows = []
    for k, box in enumerate([None] + TILES):
        tmp = tempfile.mkdtemp()
        try:
            if box is None:
                vf = f'fps={fps},scale=1280:-2'; f = fps; b = (0, 0, 1, 1)
            else:
                x, y, w, h = box
                cw, ch = int(W * w) // 2 * 2, int(H * h) // 2 * 2
                vf = f'fps={tile_fps},crop={cw}:{ch}:{int(W * x)}:{int(H * y)}'; f = tile_fps
                b = (int(W * x) / W, int(H * y) / H, cw / W, ch / H)
            subprocess.run([ff, '-v', 'error', '-i', v, '-vf', vf, '-q:v', '3', tmp + '/%05d.jpg'], check=True)
            rows += _ocr_dir(ocr, tmp, f, b)
            log(f'読み取り {k + 1}/5')
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return rows


def read_ocr_tsv(p):
    rows = []
    for l in open(p, encoding='utf-8'):
        c = l.rstrip('\n').split('\t')
        if len(c) >= 3:
            rows.append((float(c[0]), [float(x) for x in c[1].split()], c[2]))
    return rows


# ---------- 2. まとめる ----------
def iou(a, b):
    ax, ay, aw, ah = a; bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx)); iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    i = ix * iy; u = aw * ah + bw * bh - i
    return i / u if u else 0


def norm(s):
    return re.sub(r'\s', '', s)


def track(rows, step=1.0):
    tr = []
    for t, b, s in sorted(rows, key=lambda r: r[0]):
        best = None; dup = False
        for k in tr:
            if t == k['t1']:
                if iou(b, k['boxes'][-1]) > 0.3 and difflib.SequenceMatcher(None, norm(s), norm(k['texts'][-1])).ratio() > 0.5:
                    dup = True
                continue
            if t - k['t1'] > 2 * step + 0.01:
                continue
            sim = difflib.SequenceMatcher(None, norm(s), norm(k['texts'][-1])).ratio()
            o = iou(b, k['boxes'][-1])
            if o > 0.35 and sim > 0.5 and (best is None or o + sim > best[0]):
                best = (o + sim, k)
        if dup and not best:
            continue
        if best:
            k = best[1]; k['t1'] = t; k['boxes'].append(b); k['texts'].append(s)
        else:
            tr.append({'t0': t, 't1': t, 'boxes': [b], 'texts': [s]})
    out = []
    for k in tr:
        n = len(k['texts'])
        text = max(set(k['texts']), key=k['texts'].count)
        stable = k['texts'].count(text) / n
        box = [statistics.median(x[i] for x in k['boxes']) for i in range(4)]
        out.append(dict(t0=k['t0'], t1=k['t1'], box=box, text=text, n=n, stable=stable, texts=k['texts']))
    return out


def keep(ev, dur):
    s = ev['text']
    if JP.search(s):
        # 文字が1字だけ・とても小さい・一瞬だけのものは誤認識として外す
        return len(norm(s)) >= 2 and ev['box'][3] > 0.025
    # 英語：ふつうの単語の形（先頭だけ大文字など）で、大きめの文字。Tシャツの柄などの読み違い（大文字の羅列）は外す
    words = re.findall(r'[A-Za-z]+', s)
    return (sum(len(w) for w in words) >= 4 and ev['box'][3] > 0.05 and (ev['t1'] - ev['t0']) < dur * 0.3
            and all(re.fullmatch(r'[A-Z]?[a-z]+|[A-Z]{1,3}', w) for w in words))


def dedupe(evs):
    """同じ時刻に重なる読み取り（分けた所の切れ端など）は、大きい方を残す"""
    evs = sorted(evs, key=lambda e: -e['box'][2] * e['box'][3]); out = []
    for e in evs:
        x, y, w, h = e['box']; drop = False
        for o in out:
            ox, oy, ow, oh = o['box']
            ix = max(0, min(x + w, ox + ow) - max(x, ox)); iy = max(0, min(y + h, oy + oh) - max(y, oy))
            a, b2 = norm(e['text']), norm(o['text'])
            same = a in b2 or b2 in a or difflib.SequenceMatcher(None, a, b2).ratio() > 0.6
            if same and ix * iy > 0.5 * w * h and min(e['t1'], o['t1']) - max(e['t0'], o['t0']) > -0.6:
                o['t0'] = min(o['t0'], e['t0']); o['t1'] = max(o['t1'], e['t1']); drop = True; break
        if not drop:
            out.append(e)
    return out


def drop_scene(evs):
    """同じ場所・同じ文字が何度も出たり消えたりするもの＝部屋の張り紙・服の文字など（後から入れた文字ではない）"""
    groups = []
    for e in evs:
        for g in groups:
            o = g[0]
            if iou(e['box'], o['box']) > 0.4 and difflib.SequenceMatcher(None, norm(e['text']), norm(o['text'])).ratio() > 0.5:
                g.append(e); break
        else:
            groups.append([e])
    keep_, scene = [], []
    for g in groups:
        (scene if len(g) >= 5 else keep_).extend(g)
    return sorted(keep_, key=lambda e: e['t0']), scene


# ---------- 3. 時刻を細かく測る ----------
def edges(a):
    gx = np.abs(np.diff(a, axis=1))[:-1, :]; gy = np.abs(np.diff(a, axis=0))[:, :-1]
    return (gx + gy) > 60


def refine_overlay(ff, v, W, H, ev, fps=20):
    x, y, w, h = ev['box']
    px, py = int(x * W) - 6, int(y * H) - 6
    cw, ch = int(w * W) + 12, int(h * H) + 12
    px, py = max(0, px), max(0, py); cw, ch = min(cw, W - px), min(ch, H - py)
    crop = (px, py, cw - cw % 2, ch - ch % 2)
    mid = (ev['t0'] + ev['t1']) / 2
    ref = edges(grab(ff, v, mid, w=None, crop=crop))
    # 文字のない時のコマ（前後）にもある線（背景の模様）は除く
    for tb in (ev['t0'] - 1.5, ev['t1'] + 1.5):
        off = grab(ff, v, tb, w=None, crop=crop)
        if off is not None and off.shape == grab(ff, v, mid, w=None, crop=crop).shape:
            eo = edges(off)
            if (eo & ref).sum() < 0.6 * ref.sum():  # そのコマに同じ文字がまだ出ていなければ
                ref = ref & ~eo
    nref = ref.sum() or 1

    def present(a):
        return (edges(a) & ref).sum() / nref > 0.45

    s = grab_seq(ff, v, ev['t0'] - 0.8, ev['t0'] + 0.3, fps, crop=crop)
    t0 = ev['t0']
    for t, a in reversed(s):
        if not present(a):
            break
        t0 = t
    e = grab_seq(ff, v, ev['t1'] - 0.2, ev['t1'] + 0.9, fps, crop=crop)
    t1 = ev['t1']
    for t, a in e:
        if not present(a):
            break
        t1 = t
    return round(t0, 2), round(t1 + 1 / fps, 2), crop


def dark(a):
    return (a < 28).mean()


def refine_card(ff, v, t0, t1, fps=20):
    """黒い画面のカード：画面がほぼ真っ黒になっている間（文字の部分を除いて）"""
    def isblack(a):
        return dark(a) > 0.93
    s = grab_seq(ff, v, t0 - 1.0, t0 + 0.3, fps, w=160)
    a0 = t0
    for t, a in reversed(s):
        if not isblack(a):
            break
        a0 = t
    e = grab_seq(ff, v, t1 - 0.2, t1 + 1.2, fps, w=160)
    a1 = t1
    for t, a in e:
        if not isblack(a):
            break
        a1 = t
    return round(a0, 2), round(a1 + 1 / fps, 2)


def text_color(ff, v, crop, t):
    a = grab(ff, v, t, w=None, crop=crop, gray=False)
    if a is None:
        return 'FFFFFF', False
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx = a.max(2); mn = a.min(2); sat = (mx - mn) / (mx + 1)
    col = (sat > 0.45) & (mx > 120)
    if col.mean() > 0.06:
        c = np.median(a[col], axis=0)
        return '%02X%02X%02X' % tuple(int(x) for x in c), True
    # 黒い文字に白いふち（12/17 ビリビリ担当の指摘：白い文字にすると白い帯の上で読めない）
    lum = a.mean(2)
    if (lum < 60).mean() > 0.08 and (lum > 200).mean() > 0.08:
        return '000000', 'dark'
    return 'FFFFFF', False


def style_of(kind, colored, h):
    """一覧の style と文字の大きさ(fs)。読み取りの枠の高さ h から、元の日本語と同じくらいの大きさにする"""
    if kind == 'card':
        return 'Card', int(round(h * 0.74))
    if colored == 'dark':
        return 'Dark', int(round(h * 0.92))
    if colored:
        return 'Color', int(round(h * 0.85))
    return 'Label', int(round(h * 0.86))


def scan(v, d, ff, ocr, ocr_tsv=None):
    W, H, dur = probe(ff, v)
    raw = os.path.join(d, 'work', 'telop_ocr.tsv')
    if not ocr_tsv and os.path.exists(raw):
        ocr_tsv = raw  # 読み取りは済んでいる（まとめ方だけやり直す）
    if ocr_tsv:
        rows = read_ocr_tsv(ocr_tsv)
    else:
        rows = scan_ocr(ff, ocr, v)
        os.makedirs(os.path.dirname(raw), exist_ok=True)
        with open(raw, 'w', encoding='utf-8') as f:
            for t, b, txt in rows:
                f.write(f"{t}\t{' '.join(f'{z:.4f}' for z in b)}\t{txt}\n")
    evs = dedupe([e for e in track(rows) if keep(e, dur)])
    evs, scene = drop_scene(evs)
    if scene:
        print('映り込み（部屋の張り紙など）として外したもの:', sorted({e['text'] for e in scene}))
    out = []
    for e in evs:
        mid = (e['t0'] + e['t1']) / 2
        full = grab(ff, v, mid, w=160)
        is_card = full is not None and dark(full) > 0.88
        if is_card:
            t0, t1 = refine_card(ff, v, e['t0'], e['t1'])
            x, y, w, h = e['box']
            crop = (int(x * W), int(y * H), int(w * W), int(h * H))
            out.append(dict(start=t0, end=t1, kind='card', crop=crop, ja=e['text'], color='FFFFFF', colored=False))
        else:
            t0, t1, crop = refine_overlay(ff, v, W, H, e)
            col, colored = text_color(ff, v, crop, mid)
            kind = 'overlay' if JP.search(e['text']) else 'en'
            out.append(dict(start=t0, end=t1, kind=kind, crop=crop, ja=e['text'], color=col, colored=colored))
    # 同じカード（黒い画面）の行は同じ組にする
    out.sort(key=lambda r: (r['start'], r['crop'][1]))
    g = 0; last = None
    for r in out:
        if r['kind'] == 'card':
            if last and last['kind'] == 'card' and abs(r['start'] - last['start']) < 0.6:
                r['group'] = last['group']
            else:
                g += 1; r['group'] = g
            last = r
        else:
            r['group'] = 0
    os.makedirs(os.path.join(d, 'work'), exist_ok=True)
    p = os.path.join(d, 'work', 'telop_list.tsv')
    old = {}
    if os.path.exists(p):  # 訳がもう書いてあれば引き継ぐ
        for l in open(p, encoding='utf-8'):
            c = l.rstrip('\n').split('\t')
            if len(c) == len(COLS) and c[0] != 'id':
                old[c[12]] = c[13]
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\t'.join(COLS) + '\n')
        for i, r in enumerate(out, 1):
            x, y, w, h = r['crop']
            style, fs = style_of(r['kind'], r['colored'], h)
            f.write('\t'.join(str(z) for z in [i, r['start'], r['end'], r['kind'], style, x, y, w, h, fs, r['color'], r['group'], r['ja'], old.get(r['ja'], '')]) + '\n')
    print(f'{len(out)} 件 → {p}')
    return p


# ---------- 4. 消し方と置き方 ----------
def ass_color(hexrgb):
    r, g, b = hexrgb[0:2], hexrgb[2:4], hexrgb[4:6]
    return f'&H00{b}{g}{r}'


def tc(t):
    h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f'{h}:{m:02d}:{s:05.2f}'


def build(v, d, ff):
    W, H, _ = probe(ff, v)
    rows = []
    for l in open(os.path.join(d, 'work', 'telop_list.tsv'), encoding='utf-8'):
        c = l.rstrip('\n').split('\t')
        if c[0] == 'id' or len(c) < len(COLS):
            continue
        rows.append(dict(zip(COLS, c)))
    miss = [r for r in rows if r['kind'] != 'en' and not r['cn'].strip()]
    if miss:
        raise SystemExit('画面の文字の訳がまだです：' + ' / '.join(r['ja'] for r in miss[:5]))
    od = os.path.join(d, 'work', 'telop'); os.makedirs(od, exist_ok=True)
    fc = []; ev = []
    cards = {}
    for r in rows:
        if r['kind'] == 'card':
            g = cards.setdefault(r['group'], [float(r['start']), float(r['end'])])
            g[0] = min(g[0], float(r['start'])); g[1] = max(g[1], float(r['end']))
    for g, (a, b) in cards.items():
        fc.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='between(t,{a},{b})'")
    for r in rows:
        x, y, w, h, fs = (int(r[k]) for k in ('x', 'y', 'w', 'h', 'fs'))
        a, b = float(r['start']), float(r['end'])
        cx, cy = x + w // 2, y + h // 2
        skip = r['cn'].strip() == '-'  # 誤認識など：消すだけで文字は置かない
        if r['kind'] == 'card':
            a, b = cards[r['group']]
            if skip:
                continue
            ev.append((a, b, 'Card', f"{{\\pos({cx},{cy})}}{r['cn']}"))
            continue
        if r['kind'] == 'en':
            if r['cn'].strip():  # 英語は残し、右横に中国語を足す
                ev.append((a, b, 'Label', f"{{\\an4\\fs{fs}\\pos({x + w + 24},{cy})}}{r['cn']}"))
            continue
        # 映像の上の文字：その場所だけを消す（大きい文字は周りもぼかしてなじませる）
        dx, dy = max(1, x - 4), max(1, y - 4)
        dw, dh = min(W - dx - 1, w + 8), min(H - dy - 1, h + 8)
        fc.append(f"delogo=x={dx}:y={dy}:w={dw}:h={dh}:enable='between(t,{a},{b})'")
        if h > 110:  # 大きい文字だけ周りもぼかす
            bx, by = max(0, x - 30), max(0, y - 20); bw, bh = min(W - bx, w + 60), min(H - by, h + 40)
            bw -= bw % 2; bh -= bh % 2
            fc.append(f"split=2[m{len(fc)}][p{len(fc)}];[p{len(fc)}]crop={bw}:{bh}:{bx}:{by},gblur=sigma=12[b{len(fc)}];[m{len(fc)}][b{len(fc)}]overlay={bx}:{by}:enable='between(t,{a},{b})'")
        if skip:
            continue
        left = x < W * 0.12
        tag = f"\\an4\\pos({x},{cy})" if left else f"\\an5\\pos({cx},{cy})"
        if r['style'] == 'Color':
            tag += f"\\c{ass_color(r['color'])}"
        ev.append((a, b, r['style'] if r['style'] != 'Color' else 'Pink', f"{{{tag}\\fs{fs}}}{r['cn']}"))
    ass = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Card,Hiragino Sans GB,{round(62 * H / 1080)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,2,0,1,0,0,5,0,0,0,1
Style: Label,Hiragino Sans GB,{round(66 * H / 1080)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,{round(3 * H / 1080)},0,4,0,0,0,1
Style: Dark,Hiragino Sans GB,{round(66 * H / 1080)},&H00000000,&H00000000,&H00FFFFFF,&H00000000,1,0,0,0,100,100,0,0,1,{round(6 * H / 1080)},0,4,0,0,0,1
Style: Pink,Hiragino Sans GB,{round(112 * H / 1080)},&H006A2AF0,&H006A2AF0,&H00FFFFFF,&H00000000,1,0,0,0,100,100,2,0,1,{round(5 * H / 1080)},0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + ''.join(f"Dialogue: 0,{tc(a)},{tc(b)},{s},,0,0,0,,{t}\n" for a, b, s, t in sorted(ev))
    open(os.path.join(od, 'auto.ass'), 'w', encoding='utf-8').write(ass)
    fcs = '[0:v]' + ''.join(f + ',' for f in fc) + 'ass=auto.ass'
    open(os.path.join(od, 'auto_fc.txt'), 'w', encoding='utf-8').write(fcs)
    print('built', od, len(ev), 'events', len(fc), 'filters')
    return od


def restyle(v, d, ff):
    """一覧の「Label」の行だけ、文字の色(白い文字か、黒い文字に白いふちか)と大きさを測り直す。訳はそのまま"""
    p = os.path.join(d, 'work', 'telop_list.tsv')
    lines = open(p, encoding='utf-8').read().splitlines()
    out = [lines[0]]; n = 0
    for l in lines[1:]:
        c = l.split('\t')
        r = dict(zip(COLS, c))
        if len(c) == len(COLS) and r['kind'] == 'overlay' and r['style'] in ('Label', 'Dark'):
            crop = tuple(int(r[k]) for k in ('x', 'y', 'w', 'h'))
            col, colored = text_color(ff, v, crop, (float(r['start']) + float(r['end'])) / 2)
            if colored is not True:
                st, fs = style_of('overlay', colored, crop[3])
                if (st, str(fs)) != (r['style'], r['fs']):
                    n += 1
                r['style'], r['fs'], r['color'] = st, str(fs), col
                c = [r[k] for k in COLS]
        out.append('\t'.join(c))
    shutil.copy(p, p + '.before_restyle')
    open(p, 'w', encoding='utf-8').write('\n'.join(out) + '\n')
    print('restyle', n, '行を直しました')


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'scan':
        scan(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[6] if len(sys.argv) > 6 else None)
    elif cmd == 'restyle':
        restyle(sys.argv[2], sys.argv[3], sys.argv[4])
    elif cmd == 'build':
        build(sys.argv[2], sys.argv[3], sys.argv[4])
