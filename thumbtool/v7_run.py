import sys, cv2, numpy as np, make, importlib.util
from PIL import Image
from spec import RF,BF,YK,GF
src=open('v5_run.py').read().split("for ID in sys.argv[1:]:")[0]; exec(src)   # loads S (3 lines per lang)
F={'DlOd31uDsWI':['BEGINNER','초보자용','新手必看','NOVATOS'],'eZvOFC1-rc0':['BERKLEE','버클리식','柏克萊','BERKLEE'],
 'hLMW05_T1UU':['BASICS','기본편','基礎篇','LO BÁSICO'],'IG1qPQcibBo':['SAVE TIME','시간 절약','省時間','EFICAZ'],
 'xOH8t5kfelY':['RUDIMENT','루디먼트','基本技巧','RUDIMENTO'],'4IFFFlaKIvc':['BASICS','기초부터','從零開始','BÁSICO'],
 '4xMXu2JD3pw':['FIX IT','해결법','解決法','SOLUCIÓN'],'JL16KQNSCIU':['EXPLAINED','해설','解說','EXPLICADO'],
 'InktdW1-WQI':['PRO TIP','프로 팁','職業技巧','TRUCO PRO'],'Q1jAcP4NkxE':['1 MINUTE','1분 OK','1分鐘','1 MINUTO'],
 'Rlbq5LAHgJA':['SINGLES','싱글','單擊','SIMPLE']}
from v7_words import W
def boxes(ID,xr):
    if ID=='JL16KQNSCIU': ys=[(185,272),(278,393),(399,514),(520,600)]
    elif ID=='hLMW05_T1UU': ys=[(28,140),(146,346),(352,552),(560,660)]; xr=820
    else: ys=[(28,140),(146,304),(310,468),(476,584)]
    st=[YK,RF,BF,GF]; return [((22,a,xr,b),s,'l',1,0) for (a,b),s in zip(ys,st)]
for ID in sys.argv[1:]:
    xr,T=S[ID]; ims=[]
    for li,(lang,lines) in enumerate(T.items()):
        img=Image.open(f'clean/{ID}.png').convert('RGBA')
        for b,t in zip(boxes(ID,xr),W[ID][lang]): make.render(img,t,lang,*b)
        p=f'out/{ID}_{lang}_v7.jpg'; img.convert('RGB').save(p,quality=92)
        im=cv2.imread(p); cv2.rectangle(im,(0,0),(90,40),(0,0,0),-1); cv2.putText(im,lang,(6,30),0,1,(255,255,255),2); ims.append(im)
    cv2.imwrite(f'out/check_{ID}_v7.jpg',np.vstack([np.hstack(ims[:2]),np.hstack(ims[2:])]),[cv2.IMWRITE_JPEG_QUALITY,88])
