# Indonesian / Thai thumbnails from the v7 English layout (run in the thumbwork folder: clean/, fonts/, make.py, v8_run.py, v7_words.py)
# usage: python idth_run.py OUTDIR ID...   -> OUTDIR/v7/<ID>_id.jpg, <ID>_th.jpg, OUTDIR/check_<ID>_idth.jpg (en|id|th)
import sys, os, cv2, numpy as np, make, uharfbuzz as hb, freetype
from PIL import Image
from spec import RF,BF,YK,GF
from v7_words_idth import W as W2
class _M(dict):  # v7_words.py re-assigns some IDs (zhCN); merge instead of replace
    def __setitem__(s,k,v):
        if k in s: dict.__getitem__(s,k).update(v)
        else: dict.__setitem__(s,k,v)
_src=open('v7_words.py').read().replace('W={','W=_M({',1); _i=_src.index('\n}\n'); _src=_src[:_i]+'\n})\n'+_src[_i+3:]
_ns={'_M':_M}; exec(_src,_ns)
for _k,_v in _ns['W'].items():
    if 'en' in _v and _k in W2: W2[_k].setdefault('en',_v['en'])
OUT=sys.argv[1]; IDS=sys.argv[2:]; LANGS=os.environ.get('LANGS','id,th').split(',')
ns={}; exec(open('v8_run.py').read().split('for ID in sys.argv')[0],ns)
BOX,BOXL,XR,SX=ns['BOX'],ns['BOXL'],ns['XR'],ns['SX']
# these English v7 thumbnails were made with the older v7_run.py layout (no 1.15x stretch, xr from v5_run.py)
OLD={'DlOd31uDsWI','InktdW1-WQI','JL16KQNSCIU','Q1jAcP4NkxE','Rlbq5LAHgJA','eZvOFC1-rc0','xOH8t5kfelY'}
BG={'IG1qPQcibBo':'clean/IG1qPQcibBo_dec11.png'}  # background the English v7 image was made on
_n5={}; exec(open('v5_run.py').read().split("for ID in sys.argv[1:]:")[0],_n5); S5=_n5['S']
TH='fonts/NotoSansThai[wdth,wght].ttf'
_blob=hb.Blob.from_file_path(TH); _face=hb.Face(_blob)
_ft=freetype.Face(TH)
def th_mask(text,size):
    """shape with HarfBuzz (Thai marks positioned properly), rasterize with FreeType; returns tight ink mask"""
    f=hb.Font(_face); f.scale=(size*64,size*64); f.set_variations({'wght':900,'wdth':100})
    buf=hb.Buffer(); buf.add_str(text); buf.guess_segment_properties(); hb.shape(f,buf,{})
    _ft.set_char_size(size*64); _ft.set_var_design_coords(tuple({'wght':900,'wdth':100}[a.tag] for a in _ft.get_variation_info().axes))
    W_=int(sum(p.x_advance for p in buf.glyph_positions)/64)+4*size; H_=4*size; base=int(2.6*size)
    can=np.zeros((H_,W_),np.uint8); pen=2*size
    for gi,gp in zip(buf.glyph_infos,buf.glyph_positions):
        _ft.load_glyph(gi.codepoint,freetype.FT_LOAD_NO_HINTING|freetype.FT_LOAD_NO_BITMAP); _ft.glyph.render(freetype.FT_RENDER_MODE_NORMAL)
        b=_ft.glyph.bitmap
        if b.width and b.rows:
            a=np.array(b.buffer,np.uint8).reshape(b.rows,b.pitch)[:,:b.width]
            x=int(round(pen+gp.x_offset/64))+_ft.glyph.bitmap_left; y=int(round(base-gp.y_offset/64))-_ft.glyph.bitmap_top
            reg=can[y:y+b.rows,x:x+b.width]; np.maximum(reg,a,out=reg)
        pen+=gp.x_advance/64
    ys,xs=np.where(can>0); return can[ys.min():ys.max()+1,xs.min():xs.max()+1]
def render_th(img,text,box,style,align):
    """same look as make.render (stroke, outer black line, shadow), Thai shaping"""
    x0,y0,x1,y1=box; L_=x1-x0; hmax=y1-y0; fill,stc=style; size=int(hmax*1.4)
    while size>14:
        ink=th_mask(text,size); sw=max(3,int(size*0.085))
        if ink.shape[1]+2*sw<=L_ and ink.shape[0]+2*sw<=hmax: break
        size-=2
    ow=max(2,int(size*0.025)); lh,lw=ink.shape[0]+2*sw+60, ink.shape[1]+2*sw+60
    m=np.zeros((lh,lw),np.uint8); m[30+sw:30+sw+ink.shape[0],30+sw:30+sw+ink.shape[1]]=ink
    def dil(r): return cv2.dilate(m,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*r+1,2*r+1)))
    ms=dil(sw); mo=dil(sw+ow); lay=np.zeros((lh,lw,4),np.float32)
    def put(mask,col,alpha=1.0):
        a=(mask.astype(np.float32)/255*alpha)[...,None]; rgb=np.array(col,np.float32)[None,None,:]
        lay[...,:3]=rgb*a+lay[...,:3]*(1-a); lay[...,3:]=a*255+lay[...,3:]*(1-a)
    dx,dy=int(size*0.04),int(size*0.05)
    shm=cv2.GaussianBlur(np.roll(np.roll(mo,dy,0),dx,1),(0,0),max(2,size//25)); put(shm,(0,0,0),0.6)
    if stc!=(0,0,0): put(mo,(0,0,0))
    put(ms,stc); put(m,fill)
    lay=Image.fromarray(np.clip(lay,0,255).astype(np.uint8)); lw,lh=lay.size
    cy=(y0+y1)//2-lh//2
    cx=max(x0,14)-20 if align=='l' else (x0+x1)//2-lw//2
    cx=max(-20,min(cx,img.size[0]-lw+20)); img.alpha_composite(lay,(cx,cy))
def boxes(ID):
    if ID in OLD:
        xr=S5[ID][0]
        if ID=='JL16KQNSCIU': ys=[(185,272),(278,393),(399,514),(520,600)]
        elif ID=='hLMW05_T1UU': ys=[(28,140),(146,346),(352,552),(560,660)]; xr=820
        else: ys=[(28,140),(146,304),(310,468),(476,584)]
        return [(22,a,xr,b,'l') for a,b in ys]
    if ID in BOX: return BOXL.get((ID,'en'),BOX[ID])
    ys=[(190,272),(276,424),(428,576),(582,660)] if ID=='JL16KQNSCIU' else [(22,130),(134,330),(334,530),(536,630)]
    return [(22,a,XR[ID],b,'l') for a,b in ys]
M=28  # keep text (incl. outline) 28px from every edge and out of the bottom-right time label
def line_layer(ID,lang,box,style,text):
    sx=1 if ID in OLD else SX; x0,a,x1,b,al=box
    lay=Image.new('RGBA',(int(1280/sx),720),(0,0,0,0)); bx=(int(x0/sx),a,int(x1/sx),b)
    if lang=='th' and not all(ord(c)<128 or c=='¥' for c in text): render_th(lay,text,bx,style,al)
    else: make.render(lay,text,'en',bx,style,al,1,0)
    return lay.resize((1280,720),Image.LANCZOS)
def violates(L):
    A=np.array(L)[...,3]>200
    if not A.any(): return None
    ys,xs=np.where(A); r=[]
    if ys.min()<M: r.append('top')
    if ys.max()>=720-M: r.append('bottom')
    if xs.min()<M: r.append('left')
    if xs.max()>=1280-M: r.append('right')
    if A[591:,901:].any(): r.append('br-y' if ys.min()>591-40 else 'br-x')
    return r
def shift(L,dx,dy):
    a=np.array(L); o=np.zeros_like(a); H,Wd=a.shape[:2]
    o[max(0,dy):H+min(0,dy),max(0,dx):Wd+min(0,dx)]=a[max(0,-dy):H-max(0,dy),max(0,-dx):Wd-max(0,dx)]
    return Image.fromarray(o)
def try_move(L,acc):
    """move the line (no resize) to clear edges / time label, if that does not touch the lines already placed"""
    A=np.array(L)[...,3]>200; ys,xs=np.where(A); dx=dy=0
    if xs.min()<M: dx=M-xs.min()
    elif xs.max()>=1280-M: dx=(1280-M-1)-xs.max()
    if ys.max()>=720-M: dy=(720-M-1)-ys.max()
    elif ys.min()<M: dy=M-ys.min()
    if not (dx or dy): return L
    L2=shift(L,dx,dy); B=np.array(acc)[...,3]>200
    if violates(L2) or (np.array(L2)[...,3]>200)[B].any(): return L
    return L2
def layer(ID,lang,fix):
    out=Image.new('RGBA',(1280,720),(0,0,0,0)); notes=[]
    items=list(zip(boxes(ID),[YK,RF,BF,GF],W2[ID][lang])); first=[line_layer(ID,lang,*it) for it in items]
    for k,(box,s,t) in enumerate(items):
        x0,a,x1,b,al=box; L=first[k]; n=0
        others=out
        for j in range(k+1,len(items)): others=Image.alpha_composite(others,first[j])  # lines not placed yet: their first position
        if fix and violates(L):
            L=try_move(L,others)
            if not violates(L): notes.append(f'{t}: moved a little to keep 28px / time label clear')
        while fix and violates(L) and n<40:
            v=violates(L); n+=1
            if 'top' in v: a+=4
            if 'bottom' in v: b-=4
            if 'left' in v: x0+=6
            if 'right' in v: x1-=6
            if 'br-x' in v: x1-=8
            if 'br-y' in v: b-=4
            L=line_layer(ID,lang,(x0,a,x1,b,al),s,t)
            if violates(L): L=try_move(L,others)
        if n: notes.append(f'{t}: made smaller ({n} steps), now {violates(L) or "ok"}')
        out=Image.alpha_composite(out,L)
    return out,notes
os.makedirs(f'{OUT}/v7',exist_ok=True)
REF='../gh_lesson/en_thumbs/v7'
for ID in IDS:
    en_pub=cv2.imread(f'{REF}/{ID}_en.jpg')
    bg=Image.open(BG.get(ID,f'clean/{ID}.png')).convert('RGBA')
    Len,_=layer(ID,'en',False)
    en_me=cv2.cvtColor(np.array(Image.alpha_composite(bg,Len).convert('RGB')),cv2.COLOR_RGB2BGR)
    A=cv2.dilate((np.array(Len)[...,3]>0).astype(np.uint8),np.ones((7,7),np.uint8))>0
    res=np.abs(en_me.astype(int)-en_pub).max(2)
    print(ID,'en reproduced: text-area diff %.1f, background diff %.1f'%(res[A].mean(),res[~A].mean()))
    if res[~A].mean()>2.5:   # published English image has a different frame or an extra overlay: take its background where it has no text
        b=np.array(bg.convert('RGB'))[...,::-1].copy(); b[~A]=en_pub[~A]
        bg=Image.fromarray(cv2.cvtColor(b,cv2.COLOR_BGR2RGB)).convert('RGBA'); print('  background taken from the English image outside its text')
    ims=[en_pub.copy()]
    for lang in LANGS:
        L,notes=layer(ID,lang,True)
        for n in notes: print('  ',lang,n)
        out=Image.alpha_composite(bg,L).convert('RGB'); p=f'{OUT}/v7/{ID}_{lang}.jpg'; out.save(p,quality=92)
        ims.append(cv2.imread(p))
    for im,l in zip(ims,['en']+LANGS): cv2.rectangle(im,(0,0),(60,34),(0,0,0),-1); cv2.putText(im,l,(6,26),0,0.9,(255,255,255),2)
    cv2.imwrite(f'{OUT}/check_{ID}_idth.jpg',cv2.resize(np.hstack(ims),(640*len(ims),360),interpolation=cv2.INTER_AREA),[cv2.IMWRITE_JPEG_QUALITY,88])
