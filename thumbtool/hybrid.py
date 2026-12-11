# keep original thumbnail pixels; fill text areas from the aligned video background; optional rects (x0,y0,x1,y1) inside which text is inpainted with LaMa instead (video differs there, e.g. picture-in-picture)
import cv2,numpy as np,sys,json,subprocess
ID=sys.argv[1]; R=json.loads(sys.argv[2]) if len(sys.argv)>2 else []
th=cv2.resize(cv2.imread(f'src/jpthumb_{ID}.jpg'),(1280,720)); bg=cv2.imread(f'clean/{ID}.png')
m=(cv2.imread(f'clean/{ID}_mask.png',0)>20).astype(np.uint8); m=cv2.dilate(m,np.ones((9,9),np.uint8))
L=np.zeros_like(m)
for x0,y0,x1,y1 in R: L[y0:y1,x0:x1]=m[y0:y1,x0:x1]
if L.any():
    # make LaMa run on the thumbnail with video fill elsewhere already applied
    pass
a=cv2.GaussianBlur((m&(1-L)).astype(np.float32),(0,0),3)[...,None]
out=(th.astype(np.float32)*(1-a)+bg.astype(np.float32)*a).clip(0,255).astype(np.uint8)
if L.any():
    cv2.imwrite('clean/_in.png',out); cv2.imwrite('clean/_m.png',cv2.dilate(L,np.ones((5,5),np.uint8))*255)
    subprocess.run(['../chatterbox/venv/bin/python','lama/lama_run.py','clean/_in.png','clean/_m.png','clean/_out.png'],check=True)
    out=cv2.imread('clean/_out.png')
cv2.imwrite(f'clean/{ID}.png',out)
