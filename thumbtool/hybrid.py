# keep original thumbnail pixels; fill only text areas from the aligned video background
import cv2,numpy as np,sys
ID=sys.argv[1]
th=cv2.resize(cv2.imread(f'src/jpthumb_{ID}.jpg'),(1280,720)).astype(np.float32); bg=cv2.imread(f'clean/{ID}.png').astype(np.float32)
m=(cv2.imread(f'clean/{ID}_mask.png',0)>20).astype(np.uint8)
m=cv2.dilate(m,np.ones((9,9),np.uint8)); a=cv2.GaussianBlur(m.astype(np.float32),(0,0),3)[...,None]
cv2.imwrite(f'clean/{ID}.png',(th*(1-a)+bg*a).clip(0,255).astype(np.uint8))
