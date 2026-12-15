"""文字の絵を作る(ffmpeg に libass が無い Mac でも、ASS と同じ見た目で字幕・題名を焼けるように)。
白い文字に色つきの太いフチ。上ぞろえ・中央ぞろえ(ASS の Alignment 8 と同じ)。"""
import os

from PIL import Image, ImageDraw, ImageFont

from .common import FONTS

_cache = {}


def ass_color(c):
    """&H00BBGGRR → (R,G,B)"""
    h = c.replace("&H", "")[-6:]
    b, g, r = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (r, g, b)


def font(size_ass, weight="Black"):
    key = (size_ass, weight)
    if key not in _cache:
        p = os.path.join(FONTS, f"NotoSansJP_{'900Black' if weight == 'Black' else '700Bold'}.ttf")
        f0 = ImageFont.truetype(p, 100)
        asc, desc = f0.getmetrics()
        # libass は (ascent+descent) を指定サイズに合わせる
        px = max(8, int(round(size_ass * 100 / (asc + desc))))
        _cache[key] = (ImageFont.truetype(p, px), size_ass)
    return _cache[key][0]


def draw_block(img, text, size_ass, outline_color, outline_px, top, margin_l, margin_r):
    """img(RGBA 1080x1920) に、top から下へ複数行を中央ぞろえで描く。行の高さは ASS と同じく size_ass。"""
    f = font(size_ass)
    d = ImageDraw.Draw(img)
    W = img.width
    cx = margin_l + (W - margin_l - margin_r) / 2
    asc, desc = f.getmetrics()
    y = top
    lines = text.replace("\\N", "\n").split("\n")
    for ln in lines:
        if ln:
            w = d.textlength(ln, font=f)
            d.text((cx - w / 2, y + (size_ass - (asc + desc)) / 2), ln, font=f, fill=(255, 255, 255, 255),
                   stroke_width=outline_px, stroke_fill=outline_color + (255,))
        y += size_ass
    return img


def make_png(path, items, W=1080, H=1920):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for it in items:
        draw_block(img, **it)
    img.save(path)
    return path
