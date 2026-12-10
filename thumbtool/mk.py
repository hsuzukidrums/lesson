import sys, json
from PIL import Image, ImageDraw, ImageFont, ImageFilter
F='/tmp/fonts/'
def font(path, size, wght=None):
    f=ImageFont.truetype(path, size)
    if wght:
        try: f.set_variation_by_axes([wght])
        except Exception as e: pass
    return f
def draw_text(img, xy, text, fnt, fill, stroke_col=(255,255,255), sw=10, outer=(0,0,0), ow=3, shadow=True):
    x,y=xy; fill=tuple(fill); stroke_col=tuple(stroke_col)
    layer=Image.new('RGBA', img.size, (0,0,0,0)); d=ImageDraw.Draw(layer)
    if shadow:
        sh=Image.new('RGBA', img.size, (0,0,0,0)); ds=ImageDraw.Draw(sh)
        ds.text((x+5,y+6), text, font=fnt, fill=(0,0,0,150), stroke_width=sw+ow, stroke_fill=(0,0,0,150))
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(5)))
    if outer: d.text((x,y), text, font=fnt, fill=outer, stroke_width=sw+ow, stroke_fill=outer)
    d.text((x,y), text, font=fnt, fill=fill, stroke_width=sw, stroke_fill=stroke_col)
    img.alpha_composite(layer)
def fit(path, text, maxw, size, wght=None, sw=10):
    while size>20:
        f=font(path,size,wght); b=f.getbbox(text, stroke_width=sw)
        if b[2]-b[0] <= maxw: return f
        size-=4
    return f
def place(img, text, path, top, h, color, maxw=700, wght=None, sw=10, stroke_col=(255,255,255), ow=3, x=40):
    # pick size so that ink height ~ h
    size=int(h*1.3)
    while size>20:
        f=font(path,size,wght); b=f.getbbox(text, stroke_width=sw)
        if (b[3]-b[1])<=h and (b[2]-b[0])<=maxw: break
        size-=3
    b=f.getbbox(text, stroke_width=sw)
    draw_text(img,(x-b[0], top-b[1]), text, f, color, stroke_col, sw, (0,0,0), ow)
RED=(228,16,24); BLUE=(20,60,230); YEL=(255,236,0); GRN=(40,220,60)
def make(base, spec, out):
    img=Image.open(base).convert('RGBA').resize((1280,720), Image.LANCZOS)
    for s in spec: place(img, **s)
    img.convert('RGB').save(out, quality=92)
if __name__=='__main__':
    cfg=json.load(open(sys.argv[1]))
    for job in cfg: make(job['base'], job['spec'], job['out'])
