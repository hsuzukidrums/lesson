import cv2, numpy as np, make
from PIL import Image
from spec import RF,BF,YK,GF
from v7_words import W
ID='hLMW05_T1UU'; SX=1.15; XR=740
ys=[(22,130),(134,330),(334,530),(536,630)]; st=[YK,RF,BF,GF]
ims=[]
for lang in ['en','ko','zhTW','es']:
    bg=Image.open(f'clean/{ID}.png').convert('RGBA')
    lay=Image.new('RGBA',(int(1280/SX),720),(0,0,0,0))
    for (a,b),s,t in zip(ys,st,W[ID][lang]): make.render(lay,t,lang,(int(22/SX),a,int(XR/SX),b),s,'l',1,0)
    lay=lay.resize((1280,720),Image.LANCZOS)
    out=Image.alpha_composite(bg,lay).convert('RGB'); p=f'out/{ID}_{lang}_v7.jpg'; out.save(p,quality=92)
    im=cv2.imread(p); cv2.rectangle(im,(0,0),(90,40),(0,0,0),-1); cv2.putText(im,lang,(6,30),0,1,(255,255,255),2); ims.append(im)
cv2.imwrite(f'out/check_{ID}_v7.jpg',np.vstack([np.hstack(ims[:2]),np.hstack(ims[2:])]),[cv2.IMWRITE_JPEG_QUALITY,88])
