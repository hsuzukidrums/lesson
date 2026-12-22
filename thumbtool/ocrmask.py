# mask from OCR boxes (expanded for outlines) + optional extra boxes; writes clean/<ID>_mask.png
import cv2,numpy as np,sys,collections,json,os
S=os.environ.get('OCRDIR','.')
B=collections.defaultdict(list)
for l in open(S+'/ocr.tsv'):
    p,b,t=l.rstrip('\n').split('\t'); i=p.split('jpthumb_')[1][:-4]
    x,y,w,h=map(float,b.split()); B[i].append((x*1280,y*720,w*1280,h*720,t))
EX=json.load(open(S+'/extra.json')) if os.path.exists(S+'/extra.json') else {}
DROP=json.load(open(S+'/drop.json')) if os.path.exists(S+'/drop.json') else {}
for i in sys.argv[1:]:
    M=np.zeros((720,1280),np.uint8)
    for x,y,w,h,t in B[i]:
        if t in DROP.get(i,[]): continue
        e=max(10,int(h*0.22)); cv2.rectangle(M,(int(x-e),int(y-e)),(int(x+w+e),int(y+h+e)),255,-1)
    for x0,y0,x1,y1 in EX.get(i,[]): cv2.rectangle(M,(x0,y0),(x1,y1),255,-1)
    cv2.imwrite(f'clean/{i}_mask.png',M)
