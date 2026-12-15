from PIL import Image, ImageDraw, ImageFont
S=1024
def base(c1,c2):
    im=Image.new("RGBA",(S,S),(0,0,0,0)); g=Image.new("RGBA",(S,S)); d=ImageDraw.Draw(g)
    for y in range(S):
        t=y/S; d.line([(0,y),(S,y)],fill=tuple(int(c1[i]*(1-t)+c2[i]*t) for i in range(3))+(255,))
    m=Image.new("L",(S,S),0); ImageDraw.Draw(m).rounded_rectangle([60,60,S-60,S-60],radius=200,fill=255)
    im.paste(g,(0,0),m); return im
def stick(d,x0,y0,x1,y1,w,col=(240,214,160)):
    d.line([(x0,y0),(x1,y1)],fill=col,width=w); d.ellipse([x1-w*0.7,y1-w*0.7,x1+w*0.7,y1+w*0.7],fill=col)
# D: bass drum front head with play + cymbal
a=base((20,20,22),(45,45,52)); d=ImageDraw.Draw(a)
d.ellipse([292,170,820,330],fill=(220,180,60)); d.line([(556,250),(556,330)],fill=(120,120,120),width=14)
d.ellipse([222,300,802,880],fill=(170,30,40)); d.ellipse([262,340,762,840],fill=(250,250,250))
d.polygon([(460,470),(460,710),(660,590)],fill=(20,20,22))
# E: clapperboard with drumstick stripes
b=base((60,110,230),(30,60,160)); d=ImageDraw.Draw(b)
d.rounded_rectangle([190,420,834,820],radius=30,fill=(28,28,32))
d.polygon([(190,330),(820,230),(834,320),(204,420)],fill=(250,250,250))
for i in range(5):
    x=230+i*125; d.polygon([(x,330-i*20),(x+60,320-i*20),(x+75,410-i*20),(x+15,420-i*20)],fill=(28,28,32))
stick(d,290,780,690,480,34); stick(d,734,780,334,480,34)
# F: hi-hat cymbals + cut line (dashed)
c=base((150,60,200),(80,30,140)); d=ImageDraw.Draw(c)
d.line([(512,260),(512,820)],fill=(200,200,210),width=16)
d.ellipse([222,330,802,450],fill=(235,195,80)); d.ellipse([222,430,802,550],fill=(210,170,60))
for x in range(190,840,60): d.line([(x,650),(x+30,650)],fill=(255,255,255),width=12)
d.ellipse([150,610,230,690],outline=(255,255,255),width=12); d.ellipse([150,690,230,770],outline=(255,255,255),width=12)
stick(d,820,200,640,360,30)
W=3*560+80; out=Image.new("RGB",(W,700),(246,245,242)); od=ImageDraw.Draw(out)
f=ImageFont.truetype("/home/user/lesson/video-editor/app/assets/fonts/NotoSansJP_700Bold.ttf",36)
for i,(im,lab) in enumerate([(a,"D バスドラム＋再生"),(b,"E カチンコ＋スティック"),(c,"F ハイハット＋カット")]):
    sm=im.resize((480,480),Image.LANCZOS); X=60+i*560; out.paste(sm,(X,60),sm)
    tw=od.textlength(lab,font=f); od.text((X+240-tw/2,580),lab,fill=(30,30,30),font=f)
out.save("/mnt/project-files/manager/動画編集アプリ_アイコン案2.png")
for n,im in zip("DEF",[a,b,c]): im.save(f"/mnt/project-files/video-editor-app/icon_{n}.png")
