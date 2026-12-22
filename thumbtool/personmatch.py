# find the frame whose PERSON (face/hands) matches the JP thumbnail, using the camera alignment from findframe2 (src/M_ID.npy).
# usage: ID video [x0 y0 x1 y1]  (person area in 1280x720 thumb coords; default centre) -> src/frame_ID.jpg, prints top frames
import sys,subprocess,numpy as np,cv2
ID,V=sys.argv[1],sys.argv[2]; R=list(map(int,sys.argv[3:7])) if len(sys.argv)>6 else [400,0,1000,560]
FF='../bin/ffmpeg'
th=cv2.resize(cv2.imread(f'src/jpthumb_{ID}.jpg'),(1280,720)); M=np.load(f'src/M_{ID}.npy')
mk=cv2.imread(f'clean/{ID}_mask.png',0)>20
cap=cv2.VideoCapture(V); fw,fh,fps,n=int(cap.get(3)),int(cap.get(4)),cap.get(5),int(cap.get(7)); cap.release()
W,H=fw//2,fh//2
Ms=np.diag([W/fw,H/fh,1.0])@M@np.diag([2.0,2.0,1.0])   # thumb(640x360) -> frame(W x H)
x0,y0,x1,y1=[v//2 for v in R]
keep=~cv2.dilate(mk.astype(np.uint8),np.ones((9,9),np.uint8)).astype(bool); keep=cv2.resize(keep.astype(np.uint8),(640,360))[y0:y1,x0:x1]>0
import os
EDGE=os.environ.get('EDGE')=='1'
def prep(img):
    g=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY).astype(np.float32)
    if EDGE:
        g=cv2.GaussianBlur(g,(0,0),1.2); g=np.hypot(cv2.Sobel(g,cv2.CV_32F,1,0),cv2.Sobel(g,cv2.CV_32F,0,1))
    return g
T=prep(cv2.resize(th,(640,360)))[y0:y1,x0:x1]
tv=T[keep]-T[keep].mean()
def sc(fr):
    w=cv2.warpAffine(fr,Ms[:2],(640,360),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP)
    g=prep(w)[y0:y1,x0:x1][keep]; g=g-g.mean()
    return float((g*tv).sum()/np.sqrt((g*g).sum()*(tv*tv).sum()+1e-6))
def frames(ss,dur,rate):
    cmd=[FF,'-v','error','-ss',str(ss),'-i',V]+(['-t',str(dur)] if dur else [])+['-vf',f'fps={rate},scale={W}:{H}','-f','rawvideo','-pix_fmt','bgr24','-']
    p=subprocess.Popen(cmd,stdout=subprocess.PIPE); i=0
    while True:
        b=p.stdout.read(W*H*3)
        if len(b)<W*H*3: break
        yield ss+i/rate, np.frombuffer(b,np.uint8).reshape(H,W,3); i+=1
res=sorted(((sc(f),t) for t,f in frames(0,None,4)),reverse=True)
cands=[]
for s,t in res:
    if all(abs(t-c)>2 for _,c in cands): cands.append((s,t))
    if len(cands)>=4: break
print(ID,'coarse',[(round(s,3),round(t,2)) for s,t in cands])
best=(-1,)
for _,c in cands[:2]:
    for t,f in frames(max(0,c-0.5),1.0,fps):
        s=sc(f)
        if s>best[0]: best=(s,t)
s,t=best; print(ID,'best',round(s,4),round(t,3))
subprocess.run([FF,'-v','error','-y','-ss',f'{t:.3f}','-i',V,'-frames:v','1','-q:v','1',f'src/rawframe_{ID}.png'])
fr=cv2.imread(f'src/rawframe_{ID}.png')
out=cv2.warpAffine(fr,M[:2],(1280,720),flags=cv2.INTER_LANCZOS4|cv2.WARP_INVERSE_MAP,borderMode=cv2.BORDER_REPLICATE)
cv2.imwrite(f'src/frame_{ID}.jpg',out,[cv2.IMWRITE_JPEG_QUALITY,97]); open(f'src/t_{ID}.txt','w').write(f'{t:.3f} person {s:.4f}')
