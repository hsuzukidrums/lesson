# feature-based search: handles zoom/crop/flip. usage: ID video
import sys, subprocess, numpy as np, cv2
ID, vid = sys.argv[1], sys.argv[2]
FF='../bin/ffmpeg'; W,H=640,360
th=cv2.resize(cv2.imread(f'src/jpthumb_{ID}.jpg'),(1280,720))
mk=cv2.imread(f'clean/{ID}_mask.png',0)>20
keep=(~cv2.dilate(mk.astype(np.uint8),np.ones((15,15),np.uint8)).astype(bool)).astype(np.uint8)*255
sift=cv2.SIFT_create(1500)
g=lambda im: cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
kt,dt=sift.detectAndCompute(cv2.resize(g(th),(W,H)),cv2.resize(keep,(W,H)))
ktf,dtf=sift.detectAndCompute(cv2.resize(g(th[:,::-1]),(W,H)),cv2.resize(keep[:,::-1].copy(),(W,H)))
bf=cv2.BFMatcher()
def score(fr,kd):
    k,d=sift.detectAndCompute(g(fr),None)
    if d is None or len(d)<10: return 0,None
    ms=[m for m,n in bf.knnMatch(kd[1],d,k=2) if m.distance<0.75*n.distance]
    if len(ms)<8: return len(ms),None
    src=np.float32([kd[0][m.queryIdx].pt for m in ms]); dst=np.float32([k[m.trainIdx].pt for m in ms])
    A,inl=cv2.estimateAffinePartial2D(src,dst,ransacReprojThreshold=4)
    return (int(inl.sum()) if inl is not None else 0),A
def frames(ss=None,dur=None,fps=1):
    cmd=[FF,'-v','error']+(['-ss',str(ss)] if ss is not None else [])+['-i',vid]+(['-t',str(dur)] if dur else [])+['-vf',f'fps={fps},scale={W}:{H}','-f','rawvideo','-pix_fmt','bgr24','-']
    p=subprocess.Popen(cmd,stdout=subprocess.PIPE); i=0
    while True:
        b=p.stdout.read(W*H*3)
        if len(b)<W*H*3: break
        yield (ss or 0)+i/fps, np.frombuffer(b,np.uint8).reshape(H,W,3); i+=1
best=(0,)
for t,fr in frames():
    for fl,kd in ((0,(kt,dt)),(1,(ktf,dtf))):
        s,A=score(fr,kd)
        if s>best[0]: best=(s,t,fl)
print('coarse',best)
s0,t0,fl=best; kd=(ktf,dtf) if fl else (kt,dt); best=(0,)
for t,fr in frames(max(0,t0-1),2,30):
    s,A=score(fr,kd)
    if s>best[0]: best=(s,t,A)
s,t,A=best; print('fine',s,round(t,3),A)
subprocess.run([FF,'-v','error','-y','-ss',str(t),'-i',vid,'-frames:v','1','-q:v','1',f'src/rawframe_{ID}.png'])
fr=cv2.imread(f'src/rawframe_{ID}.png'); fh,fw=fr.shape[:2]
# A maps thumb(640x360) -> frame(640x360); build map thumb(1280x720)->frame(full)
S=np.diag([fw/W,fh/H,1.0]); A3=np.vstack([A,[0,0,1]]); T=np.diag([W/1280,H/720,1.0])
if fl: F=np.array([[-1,0,1279],[0,1,0],[0,0,1.0]]); M=S@A3@T@F
else: M=S@A3@T
out=cv2.warpAffine(fr,M[:2],(1280,720),flags=cv2.INTER_LANCZOS4|cv2.WARP_INVERSE_MAP,borderMode=cv2.BORDER_REPLICATE)
cv2.imwrite(f'src/frame_{ID}.jpg',out,[cv2.IMWRITE_JPEG_QUALITY,97])
cv2.imwrite(f'fcmp_{ID}.jpg',cv2.resize(np.hstack([th,out]),(1600,450)))
print('scale',round(np.sqrt(abs(np.linalg.det(M[:2,:2]))),3))
np.save(f'src/M_{ID}.npy',M); open(f'src/t_{ID}.txt','w').write(str(t)+' '+str(fl))
