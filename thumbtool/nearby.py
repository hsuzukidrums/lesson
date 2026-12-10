import cv2,numpy as np,sys,glob
ID,t0,cx=sys.argv[1],float(sys.argv[2]),int(sys.argv[3])
title=[l.split('\t')[1].strip() for l in open('titles.tsv') if l.startswith(ID)][0]
V=[p for p in glob.glob('/Users/suzukihironori/Downloads/*.mp4') if title[:12] in p][0]
cap=cv2.VideoCapture(V); fps=cap.get(5); S='/private/tmp/claude-501/s/620713791709/scratchpad'
want=sorted(set(int(t*fps) for t in np.arange(max(0,t0-8),t0+8,0.4)))
cs=[];i=int(want[0]); cap.set(1,i)
for i in range(want[0],want[-1]+1):
    ok=cap.grab()
    if not ok: break
    if i in want:
        _,f=cap.retrieve(); f=cv2.resize(f,(1280,720)); cv2.imwrite(f'{S}/nb_{ID}_{i/fps:.1f}.jpg',f)
        c=cv2.resize(f[0:300,cx-200:cx+200],(200,150)); cv2.putText(c,f'{i/fps:.1f}',(2,16),0,0.5,(0,255,255),2); cs.append(c)
cs+=[np.zeros_like(cs[0])]*((-len(cs))%10)
cv2.imwrite(f'{S}/nb_{ID}.jpg',np.vstack([np.hstack(cs[r:r+10]) for r in range(0,len(cs),10)]))
print(V)
