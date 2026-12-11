# big layout (red/blue ~27% height), text stretched 1.15x wide; overwrites *_v7.jpg
import sys, cv2, numpy as np, make
from PIL import Image
from spec import RF,BF,YK,GF
from v7_words import W
XR={'DlOd31uDsWI':640,'eZvOFC1-rc0':720,'hLMW05_T1UU':740,'IG1qPQcibBo':580,'xOH8t5kfelY':620,'4IFFFlaKIvc':650,
    '4xMXu2JD3pw':610,'JL16KQNSCIU':780,'InktdW1-WQI':620,'Q1jAcP4NkxE':590,'Rlbq5LAHgJA':700,'x_41YbagY1k':560,'tkEED1m6sdM':640,'AcUnmxE32jw':600}
SX=1.15
# per-video boxes (x0,y0,x1,y1,align) when the original thumbnail's layout needs it
BOX={'AcUnmxE32jw':[(22,22,560,130,'l'),(30,212,1190,412,'c'),(640,418,1250,566,'c'),(22,580,880,690,'l')]}
for ID in sys.argv[1:]:
    ys=[(190,272),(276,424),(428,576),(582,660)] if ID=='JL16KQNSCIU' else [(22,130),(134,330),(334,530),(536,630)]
    ims=[]
    for lang in ['en','ko','zhTW','es']:
        bg=Image.open(f'clean/{ID}.png').convert('RGBA')
        lay=Image.new('RGBA',(int(1280/SX),720),(0,0,0,0))
        if ID in BOX:
            for (x0,a,x1,b,al),s,t in zip(BOX[ID],[YK,RF,BF,GF],W[ID][lang]): make.render(lay,t,lang,(int(x0/SX),a,int(x1/SX),b),s,al,1,0)
        else:
            for (a,b),s,t in zip(ys,[YK,RF,BF,GF],W[ID][lang]): make.render(lay,t,lang,(int(22/SX),a,int(XR[ID]/SX),b),s,'l',1,0)
        out=Image.alpha_composite(bg,lay.resize((1280,720),Image.LANCZOS)).convert('RGB'); p=f'out/{ID}_{lang}_v7.jpg'; out.save(p,quality=92)
        im=cv2.imread(p); cv2.rectangle(im,(0,0),(90,40),(0,0,0),-1); cv2.putText(im,lang,(6,30),0,1,(255,255,255),2); ims.append(im)
    cv2.imwrite(f'out/check_{ID}_v7.jpg',np.vstack([np.hstack(ims[:2]),np.hstack(ims[2:])]),[cv2.IMWRITE_JPEG_QUALITY,88])
