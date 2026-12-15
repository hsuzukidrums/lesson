from PIL import Image, ImageDraw, ImageFilter, ImageFont
import math
S=1024
def base(c1,c2):
    im=Image.new("RGBA",(S,S),(0,0,0,0))
    g=Image.new("RGBA",(S,S))
    d=ImageDraw.Draw(g)
    for y in range(S):
        t=y/S; d.line([(0,y),(S,y)],fill=tuple(int(c1[i]*(1-t)+c2[i]*t) for i in range(3))+(255,))
    m=Image.new("L",(S,S),0); ImageDraw.Draw(m).rounded_rectangle([60,60,S-60,S-60],radius=200,fill=255)
    im.paste(g,(0,0),m); return im
def stick(d,x0,y0,x1,y1,w,col=(240,214,160)):
    d.line([(x0,y0),(x1,y1)],fill=col,width=w)
    d.ellipse([x1-w*0.7,y1-w*0.7,x1+w*0.7,y1+w*0.7],fill=col)
# A: snare + play
a=base((32,40,70),(14,18,36)); d=ImageDraw.Draw(a)
cx,cy=512,560
d.rectangle([cx-300,cy-60,cx+300,cy+150],fill=(200,40,50))
for i in range(-220,241,110): d.rounded_rectangle([cx+i-12,cy-10,cx+i+12,cy+110],radius=8,fill=(235,235,240))
d.ellipse([cx-300,cy+60,cx+300,cy+240],fill=(200,40,50))
d.ellipse([cx-300,cy-150,cx+300,cy+30],fill=(245,245,248),outline=(200,200,210),width=10)
d.polygon([(cx-45,cy-105),(cx-45,cy-15),(cx+65,cy-60)],fill=(31,95,214))
stick(d,230,230,400,420,30); stick(d,800,230,640,420,30)
# B: sticks crossed over film strip
b=base((255,150,60),(220,70,40)); d=ImageDraw.Draw(b)
stick(d,150,880,700,170,44); stick(d,874,880,324,170,44)
d.rounded_rectangle([170,300,854,700],radius=30,fill=(30,30,34))
for x in range(200,840,90):
    d.rounded_rectangle([x,320,x+50,360],radius=8,fill=(255,255,255)); d.rounded_rectangle([x,640,x+50,680],radius=8,fill=(255,255,255))
d.rounded_rectangle([210,385,814,615],radius=18,fill=(70,70,80)); d.polygon([(465,440),(465,560),(570,500)],fill=(255,255,255))

# C: waveform with cut + stick
c=base((40,170,140),(20,90,120)); d=ImageDraw.Draw(c)
import random; random.seed(3)
x=170
while x<860:
    if 440<x<560: x+=12; continue
    h=random.choice([60,120,200,260,160,90])*(1.0 if (x<440 or x>560) else 0.2)
    d.rounded_rectangle([x,512-h,x+18,512+h],radius=9,fill=(255,255,255)); x+=34
d.line([(450,250),(450,780)],fill=(255,220,80),width=10); d.line([(550,250),(550,780)],fill=(255,220,80),width=10)
pass
W=3*560+80; out=Image.new("RGB",(W,700),(246,245,242)); od=ImageDraw.Draw(out)
try: f=ImageFont.truetype("/home/user/lesson/video-editor/app/assets/fonts/NotoSansJP_700Bold.ttf",36)
except: f=ImageFont.load_default()
for i,(im,lab) in enumerate([(a,"A 小太鼓＋再生"),(b,"B スティック＋フィルム"),(c,"C 音の波＋カット")]):
    sm=im.resize((480,480),Image.LANCZOS); X=60+i*560
    out.paste(sm,(X,60),sm)
    tw=od.textlength(lab,font=f); od.text((X+240-tw/2,580),lab,fill=(30,30,30),font=f)
out.save("/mnt/project-files/video-editor-app/アイコン案.png")
for n,im in zip("ABC",[a,b,c]): im.save(f"/mnt/project-files/video-editor-app/icon_{n}.png")
