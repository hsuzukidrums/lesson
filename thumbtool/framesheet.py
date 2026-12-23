# contact sheet of player frames (frames/<ID>_frames.bin) ranked by similarity to the JP thumbnail; also crops the black player bars
# usage: python framesheet.py ID [N]  -> frames/sheet_<ID>.jpg ; python framesheet.py ID --save SEC -> src/frame_<ID>.jpg (1280x720)
import sys,json,struct,numpy as np,cv2
ID=sys.argv[1]
SRC=sys.argv[sys.argv.index('--src')+1] if '--src' in sys.argv else ID   # take the frame from another video of the same shoot
d=open(f'frames/{SRC}_frames.bin','rb').read(); n=struct.unpack('>I',d[:4])[0]; H=json.loads(d[4:4+n]); p=4+n; fr=[]
for t,l in H['times']:
    fr.append((t,cv2.imdecode(np.frombuffer(d[p:p+l],np.uint8),1))); p+=l
def run(v):   # longest contiguous run of True -> (start,end)
    best=(0,-1); st=None
    for k,x in enumerate(list(v)+[False]):
        if x and st is None: st=k
        if not x and st is not None:
            if k-1-st>best[1]-best[0]: best=(st,k-1)
            st=None
    return best
def bbox(f):
    g=f.max(2).astype(float); r=run(g.mean(1)>12); c=run(g.mean(0)>12)
    return (r[0],r[1],c[0],c[1]) if r[1]-r[0]>200 and c[1]-c[0]>200 else None
BB=np.median(np.array([b for b in (bbox(f) for _,f in fr) if b]),0).astype(int)   # the video area (captions in the black bars are cut off)
def crop(f):
    f=f[BB[0]:BB[1]+1,BB[2]:BB[3]+1]; h,w=f.shape[:2]
    if w/h>16/9+0.02: nw=int(h*16/9); f=f[:,(w-nw)//2:(w-nw)//2+nw]
    elif w/h<16/9-0.02: nh=int(w*9/16); f=f[(h-nh)//2:(h-nh)//2+nh]
    return cv2.resize(f,(1280,720),interpolation=cv2.INTER_LANCZOS4)
if '--save' in sys.argv:
    t=float(sys.argv[sys.argv.index('--save')+1]); f=[x for tt,x in fr if tt==t][0]
    cv2.imwrite(f'src/frame_{ID}.jpg',crop(f),[cv2.IMWRITE_JPEG_QUALITY,97]); open(f'src/t_{ID}.txt','w').write(f'{t} {SRC}_frames.bin'); sys.exit()
N=int(sys.argv[2]) if len(sys.argv)>2 else 15
th=cv2.resize(cv2.imread(f'src/jpthumb_{ID}.jpg'),(160,90)).astype(np.float32)
sc=[]
for t,f in fr:
    c=crop(f); s=cv2.resize(c,(160,90)).astype(np.float32); sc.append((float(np.abs(s-th).mean()),t,c))
sc.sort(key=lambda x:x[0]); ims=[cv2.resize(cv2.imread(f'src/jpthumb_{ID}.jpg'),(480,270))]
for s,t,c in sc[:N]:
    im=cv2.resize(c,(480,270)); cv2.putText(im,f't={t}',(8,30),0,1,(0,0,255),2); ims.append(im)
while len(ims)%4: ims.append(np.zeros_like(ims[0]))
cv2.imwrite(f'frames/sheet_{ID}.jpg',np.vstack([np.hstack(ims[k:k+4]) for k in range(0,len(ims),4)]),[cv2.IMWRITE_JPEG_QUALITY,75])
print(ID,len(fr),'frames; size',fr[0][1].shape)
