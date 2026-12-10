# match JP thumbnail by person ROI (face+hands), excluding text mask. usage: ID video x0 y0 x1 y1 [t0 t1]
import cv2,numpy as np,sys
ID,V=sys.argv[1],sys.argv[2]; x0,y0,x1,y1=map(int,sys.argv[3:7])
rng=tuple(map(float,sys.argv[7:9])) if len(sys.argv)>8 else None
th=cv2.resize(cv2.imread(f'src/jpthumb_{ID}.jpg'),(1280,720))
mk=cv2.imread(f'clean/{ID}_mask.png',0)>20
keep=~cv2.dilate(mk.astype(np.uint8),np.ones((15,15),np.uint8)).astype(bool)
K=keep[y0:y1,x0:x1]; T=cv2.cvtColor(th,cv2.COLOR_BGR2GRAY)[y0:y1,x0:x1].astype(np.float32)
def sc(f,sub=1):
    g=cv2.cvtColor(cv2.resize(f,(1280,720)),cv2.COLOR_BGR2GRAY)[y0:y1,x0:x1].astype(np.float32)
    k=K[::sub,::sub]; a=g[::sub,::sub][k]; b=T[::sub,::sub][k]; a=a-a.mean(); b=b-b.mean()
    return float((a*b).sum()/np.sqrt((a*a).sum()*(b*b).sum()+1e-6))
cap=cv2.VideoCapture(V); fps=cap.get(5); n=int(cap.get(7))
if rng: s0,s1=int(rng[0]*fps),int(rng[1]*fps); st=1
else: s0,s1=0,n; st=int(__import__("os").environ.get("ST",max(1,int(fps/3))))
cap.set(1,s0); res=[]
for i in range(s0,s1):
    if not cap.grab(): break
    if (i-s0)%st==0:
        _,f=cap.retrieve(); res.append((sc(f,4 if st>1 else 1),i))
res.sort(reverse=True)
print(ID,'top',[(round(s,4),i,round(i/fps,3)) for s,i in res[:8]])
