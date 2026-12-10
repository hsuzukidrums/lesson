import cv2,numpy as np,sys
ID,V=sys.argv[1],sys.argv[2]
th=cv2.resize(cv2.imread(f'src/jpthumb_{ID}.jpg'),(1280,720))
mk=cv2.imread(f'clean/{ID}_mask.png',0)>20
keep=~cv2.dilate(mk.astype(np.uint8),np.ones((21,21),np.uint8)).astype(bool)
keep[590:,900:]=False
def P(im,w,h): return cv2.resize(cv2.cvtColor(im,cv2.COLOR_BGR2GRAY),(w,h),interpolation=cv2.INTER_AREA).astype(np.float32)
K1=cv2.resize(keep.astype(np.uint8),(160,90),interpolation=cv2.INTER_NEAREST)>0;T1=P(th,160,90)
K2=cv2.resize(keep.astype(np.uint8),(640,360),interpolation=cv2.INTER_NEAREST)>0;T2=P(th,640,360)
def sc(g,t,k):
    a=g[k]-g[k].mean();b=t[k]-t[k].mean();return float((a*b).sum()/np.sqrt((a*a).sum()*(b*b).sum()+1e-6))
cur=sc(P(cv2.imread(f'clean/{ID}.png'),640,360),T2,K2)
cap=cv2.VideoCapture(V);fps=cap.get(5);n=int(cap.get(7));res=[]
for i in range(n):
    if not cap.grab():break
    if i%5==0:
        _,f=cap.retrieve();res.append((sc(P(f,160,90),T1,K1),i))
res.sort(reverse=True);cands=[]
for s,i in res:
    if all(abs(i-j)>fps*2 for j in cands):cands.append(i)
    if len(cands)>=3:break
best=(-1,0)
for c in cands:
    cap.set(1,max(0,c-8))
    for i in range(max(0,c-8),c+9):
        ok,f=cap.read()
        if not ok:break
        s=sc(P(f,640,360),T2,K2)
        if s>best[0]:best=(s,i)
print(ID,'current %.4f'%cur,'best %.4f'%best[0],'frame',best[1],'t=%.3f'%(best[1]/fps),'fps',fps,flush=True)
open(f'src/audit_{ID}.txt','w').write(f'{best[1]} {best[1]/fps:.3f} {best[0]:.4f} {cur:.4f}')
