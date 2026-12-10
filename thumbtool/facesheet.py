# usage: ID video fx0 fy0 fx1 fy1 chosen_frame cand1,cand2,...  -> out/face_ID.jpg (original | chosen | candidates), zoom so crop height=480
import cv2,numpy as np,sys
ID,V=sys.argv[1],sys.argv[2]; x0,y0,x1,y1=map(int,sys.argv[3:7]); ch=int(sys.argv[7]); cs=[int(c) for c in sys.argv[8].split(',')]
th=cv2.resize(cv2.imread(f'src/jpthumb_{ID}.jpg'),(1280,720)); cap=cv2.VideoCapture(V); fps=cap.get(5)
def fr(i): cap.set(1,i); _,f=cap.read(); return cv2.resize(f,(1280,720))
z=360/(y1-y0)
def tile(im,lab,col=(0,255,255)):
    t=cv2.resize(im[y0:y1,x0:x1],None,fx=z,fy=z,interpolation=cv2.INTER_CUBIC); cv2.rectangle(t,(0,0),(t.shape[1],34),(0,0,0),-1); cv2.putText(t,lab,(6,26),0,0.75,col,2); return t
top=[tile(th,'ORIGINAL THUMB'),tile(fr(ch),f'CHOSEN #{ch} {ch/fps:.3f}s',(0,255,0))]
bot=[tile(fr(c),f'#{c} {c/fps:.3f}s') for c in cs]
w=max(sum(t.shape[1] for t in top),sum(t.shape[1] for t in bot))
pad=lambda r: np.hstack(r+[np.zeros((r[0].shape[0],w-sum(t.shape[1] for t in r),3),np.uint8)]) if w>sum(t.shape[1] for t in r) else np.hstack(r)
cv2.imwrite(f'out/face_{ID}.jpg',np.vstack([pad(top),pad(bot)]),[cv2.IMWRITE_JPEG_QUALITY,88])
if len(sys.argv)>9: cv2.imwrite(f'src/frame_{ID}.jpg',fr(ch),[cv2.IMWRITE_JPEG_QUALITY,97])
