# 簡体字の表紙（4段：黄・赤・青・緑）を作る。ビリビリ担当の thumbwork の仕組みをそのまま使う。
# usage: python thumb_zh.py <thumbwork> <YouTubeのID> <thumb_words.txt> <出力.jpg>
import sys, os, re
TW, ID, WORDS, OUT = sys.argv[1:5]
os.chdir(TW); sys.path.insert(0, TW)
import make  # noqa: E402
from PIL import Image  # noqa: E402
from spec import RF, BF, YK, GF  # noqa: E402
words = [l.strip() for l in open(WORDS, encoding='utf-8') if l.strip()][:4]
if len(words) != 4:
    raise SystemExit('表紙の言葉（thumb_words.txt）は4行にしてください')
xr = 600
m = re.search(r"'" + re.escape(ID) + r"':(\d+)", open('v8_run.py', encoding='utf-8').read())
if m:
    xr = int(m.group(1))
bgp = f'clean/{ID}.png'
if not os.path.exists(bgp):
    raise SystemExit('表紙の背景（文字を消した元の表紙）がありません')
SX = 1.15; ys = [(22, 130), (134, 330), (334, 530), (536, 630)]
bg = Image.open(bgp).convert('RGBA').resize((1280, 720)); lay = Image.new('RGBA', (int(1280 / SX), 720), (0, 0, 0, 0))
for (a, b), s, t in zip(ys, [YK, RF, BF, GF], words):
    make.render(lay, t, 'zhCN', (int(22 / SX), a, int(xr / SX), b), s, 'l', 1, 0)
Image.alpha_composite(bg, lay.resize((1280, 720), Image.LANCZOS)).convert('RGB').save(OUT, quality=92)
print('thumb', OUT)
