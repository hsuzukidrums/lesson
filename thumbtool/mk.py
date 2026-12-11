import cv2,numpy as np,sys,json
ID=sys.argv[1]; bx=json.loads(sys.argv[2])
im=cv2.resize(cv2.imread(f'src/jpthumb_{ID}.jpg'),(1280,720)); hsv=cv2.cvtColor(im,cv2.COLOR_BGR2HSV)
mode=sys.argv[3] if len(sys.argv)>3 else 'std'
cand=((im.min(2)>200)|((hsv[...,1]>130)&(hsv[...,2]>110))|((im.max(2)<40) if mode=='std' else False)|(((hsv[...,1]>50)&(hsv[...,2]>150)) if mode=='loose' else False)).astype(np.uint8)
M=np.zeros((720,1280),np.uint8)
for x0,y0,x1,y1 in bx: M[y0:y1,x0:x1]=cand[y0:y1,x0:x1]
M=cv2.morphologyEx(M,cv2.MORPH_CLOSE,np.ones((11,11),np.uint8)); M=cv2.dilate(M,np.ones((11,11),np.uint8))
cv2.imwrite(f'clean/{ID}_mask.png',M*255)
v=im.copy(); v[M>0]=(255,0,255); cv2.imwrite(f'/private/tmp/claude-501/s/620713791709/scratchpad/m_{ID}.jpg',cv2.resize(v,(640,360)))
