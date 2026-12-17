import cv2,numpy as np,sys
I=sys.argv[1]
C={'Y':lambda b,g,r:(r>200)&(g>190)&(b<90),'R':lambda b,g,r:(r>170)&(g<70)&(b<70),'B':lambda b,g,r:(b>170)&(r<70)&(g<110),'G':lambda b,g,r:(g>150)&(r<130)&(b<110)}
bg=cv2.imread(f'clean/{I}.png').astype(int)
for l in ('en','ko','zhTW','es'):
    o=cv2.imread(f'out/{I}_{l}_v7.jpg').astype(int);ch=np.abs(o-bg).sum(2)>60;b,g,r=o[...,0],o[...,1],o[...,2];out=[]
    for k,f in C.items():
        m=(f(b,g,r)&ch).astype(np.uint8); ys=np.where(m.sum(1)>4)[0]
        out.append(f"{k}{(ys.max()-ys.min())/7.2:.0f}%" if len(ys) else k+'-')
    print(l,' '.join(out))
