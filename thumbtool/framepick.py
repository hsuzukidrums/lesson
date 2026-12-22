# pick the player frame (frames/<ID>_frames.bin: 4-byte BE header length, JSON {"id","times":[[sec,len],...]}, then JPEGs)
# that best matches the JP thumbnail outside the text (clean/<ID>_mask.png), align it (SIFT affine) -> src/frame_<ID>.jpg
# usage: python framepick.py ID [rank]   (rank 0 = best; prints top 5 with seconds; sheet in frames/pick_<ID>.jpg)
import sys,json,struct,numpy as np,cv2
ID=sys.argv[1]; RANK=int(sys.argv[2]) if len(sys.argv)>2 else 0
d=open(f'frames/{ID}_frames.bin','rb').read(); n=struct.unpack('>I',d[:4])[0]; H=json.loads(d[4:4+n]); p=4+n; fr=[]
for t,l in H['times']:
    fr.append((t,cv2.imdecode(np.frombuffer(d[p:p+l],np.uint8),1))); p+=l
th=cv2.resize(cv2.imread(f'src/jpthumb_{ID}.jpg'),(1280,720))
mk=cv2.imread(f'clean/{ID}_mask.png',0)>20
keep=(~cv2.dilate(mk.astype(np.uint8),np.ones((15,15),np.uint8)).astype(bool)).astype(np.uint8)*255
sift=cv2.SIFT_create(3000); g=lambda a: cv2.cvtColor(a,cv2.COLOR_BGR2GRAY)
kt,dt=sift.detectAndCompute(g(th),keep); bf=cv2.BFMatcher(); res=[]
for t,f in fr:
    f=cv2.resize(f,(1280,720)); k,dd=sift.detectAndCompute(g(f),None)
    if dd is None: continue
    ms=[m for m,nn in bf.knnMatch(dt,dd,k=2) if m.distance<0.75*nn.distance]
    if len(ms)<8: res.append((0,t,None,f)); continue
    A,inl=cv2.estimateAffinePartial2D(np.float32([kt[m.queryIdx].pt for m in ms]),np.float32([k[m.trainIdx].pt for m in ms]),ransacReprojThreshold=4)
    s=int(inl.sum()) if inl is not None else 0
    w=cv2.warpAffine(f,A,(1280,720),flags=cv2.INTER_LANCZOS4|cv2.WARP_INVERSE_MAP,borderMode=cv2.BORDER_REPLICATE) if A is not None else f
    kb=keep>0; c=np.corrcoef(g(w)[kb].astype(float),g(th)[kb].astype(float))[0,1]
    res.append((s*max(c,0),t,A,w))
res.sort(key=lambda r:-r[0])
print(ID,[(round(r[0],1),r[1]) for r in res[:5]])
sh=[cv2.resize(th,(640,360))]+[cv2.putText(cv2.resize(r[3],(640,360)),f'{i} t={r[1]}',(10,30),0,1,(0,0,255),2) for i,r in enumerate(res[:5])]
cv2.imwrite(f'frames/pick_{ID}.jpg',np.vstack([np.hstack(sh[0:3]),np.hstack(sh[3:6])]),[cv2.IMWRITE_JPEG_QUALITY,80])
cv2.imwrite(f'src/frame_{ID}.jpg',res[RANK][3],[cv2.IMWRITE_JPEG_QUALITY,97]); open(f'src/t_{ID}.txt','w').write(f'{res[RANK][1]} frames.bin')
