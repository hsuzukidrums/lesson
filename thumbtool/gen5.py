# v7 thumbnails in 5 languages (en, ko, zhTW, id, th) for new videos. Run in the thumbwork folder.
# usage: python gen5.py OUTDIR ID...  -> OUTDIR/v7/<ID>_<lang>.jpg, OUTDIR/check_<ID>_v7.jpg, OUTDIR/compare/compare_<ID>.jpg
# words: v7_words.py (en/ko/zhTW) + v7_words_idth.py (id/th); layout: BOX in v8_run.py or BOX5 below; face/hand area for the compare sheet: FACE below
import sys, os, cv2, numpy as np
_argv=sys.argv; sys.argv=[_argv[0],_argv[1],'NONE']
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'idth_run.py')).read().split("os.makedirs(f'{OUT}/v7'")[0])
sys.argv=_argv; OUT=sys.argv[1]; IDS=sys.argv[2:]
LANGS=['en','ko','zhTW','id','th']
for _k,_v in _ns['W'].items():
    if _k in W2:
        for l in ('en','ko','zhTW'):
            if l in _v: W2[_k].setdefault(l,_v[l])
# (x0,y0,x1,y1,align) per line, in 1280x720, order: yellow, red, blue, green
BOX5={}
FACE={}   # (x0,y0,x1,y1) face+hands area for the compare sheet
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'v7_layout_new.py')).read())
BOX.update(BOX5)
def line_layer(ID,lang,box,style,text):
    x0,a,x1,b,al=box; sx=SX
    lay=Image.new('RGBA',(int(1280/sx),720),(0,0,0,0)); bx=(int(x0/sx),a,int(x1/sx),b)
    asc=all(ord(c)<128 or c in '¥' for c in text)
    if lang=='th' and not asc: render_th(lay,text,bx,style,al)
    elif lang in ('ko','zhTW') and not asc: make.render(lay,text,lang,bx,style,al,1,0)
    else: make.render(lay,text,'en',bx,style,al,1,0)
    return lay.resize((1280,720),Image.LANCZOS)
def boxes(ID): return BOX[ID]
os.makedirs(f'{OUT}/v7',exist_ok=True); os.makedirs(f'{OUT}/compare',exist_ok=True)
def lab(im,t):
    im=im.copy(); cv2.rectangle(im,(0,0),(14+18*len(t),40),(0,0,0),-1); cv2.putText(im,t,(6,30),0,1,(255,255,255),2); return im
for ID in IDS:
    bg=Image.open(f'clean/{ID}.png').convert('RGBA')
    if os.path.exists(f'clean/{ID}_keep.png'):   # parts of the JP thumbnail kept as is (e.g. a photo inset)
        ks=f'clean/{ID}_keepsrc.png'   # JP thumbnail with text inpainted inside the kept part
        jp=Image.open(ks if os.path.exists(ks) else f'src/jpthumb_{ID}.jpg').convert('RGBA').resize((1280,720)); k=Image.open(f'clean/{ID}_keep.png').convert('L')
        bg=Image.composite(jp,bg,k)
    ims={}
    for lang in LANGS:
        L,notes=layer(ID,lang,True)
        for n in notes: print('  ',ID,lang,n)
        out=Image.alpha_composite(bg,L).convert('RGB'); p=f'{OUT}/v7/{ID}_{lang}.jpg'; out.save(p,quality=92); ims[lang]=cv2.imread(p)
    jp=cv2.resize(cv2.imread(f'src/jpthumb_{ID}.jpg'),(1280,720))
    g=[lab(jp,'JP')]+[lab(ims[l],l) for l in LANGS]
    cv2.imwrite(f'{OUT}/check_{ID}_v7.jpg',cv2.resize(np.vstack([np.hstack(g[0:3]),np.hstack(g[3:6])]),(1920,720),interpolation=cv2.INTER_AREA),[cv2.IMWRITE_JPEG_QUALITY,88])
    top=np.hstack([lab(jp,'original'),lab(ims['en'],'en')])
    x0,y0,x1,y1=FACE.get(ID,(380,0,900,400)); b=cv2.cvtColor(np.array(bg.convert('RGB')),cv2.COLOR_RGB2BGR)
    z=lambda im: cv2.resize(im[y0:y1,x0:x1],(1280,int(1280*(y1-y0)/(x1-x0))),interpolation=cv2.INTER_CUBIC)
    bot=np.hstack([lab(z(jp),'original: face/hands'),lab(z(b),'new background')])
    cv2.imwrite(f'{OUT}/compare/compare_{ID}.jpg',cv2.resize(np.vstack([top,bot]),None,fx=0.5,fy=0.5,interpolation=cv2.INTER_AREA),[cv2.IMWRITE_JPEG_QUALITY,88])
    print(ID,'ok',flush=True)
# checks (12/23): green line letter height (fill only) >= 34px, no leftover black box in the background
for ID in IDS:
    bgc=cv2.imread(f'clean/{ID}.png'); dk=(bgc.max(2)<18).astype(np.uint8)
    nl,lab_,st,_=cv2.connectedComponentsWithStats(dk)
    big=[tuple(st[k][:4]) for k in range(1,nl) if st[k][4]>15000 and st[k][4]>0.6*st[k][2]*st[k][3]]
    if big: print('  CHECK',ID,'black box in background',big)
    for lang in LANGS:
        a=np.array(layer(ID,lang,True)[0]).astype(int)   # final layer, after the margin fixes
        f=(a[...,3]>200)&(a[...,1]>150)&(a[...,0]<120)&(a[...,2]<120)   # green fill only
        ys=np.where(f.sum(1)>2)[0]; h=ys.max()-ys.min()+1 if len(ys) else 0
        if h<int(os.environ.get("GMIN","34")): print('  CHECK',ID,lang,'green too small',h,W2[ID][lang][3])
