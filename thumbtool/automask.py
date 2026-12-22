# rough text mask of a JP thumbnail (white / vivid colour / heavy outline pixels, grown), for matching only. usage: ID...
import cv2,numpy as np,sys
for ID in sys.argv[1:]:
    im=cv2.resize(cv2.imread(f'src/jpthumb_{ID}.jpg'),(1280,720)); hsv=cv2.cvtColor(im,cv2.COLOR_BGR2HSV)
    c=((im.min(2)>205)|((hsv[...,1]>150)&(hsv[...,2]>130))).astype(np.uint8)
    # keep only blobs that sit next to dark/white outline (text-like): density filter
    d=cv2.blur(c.astype(np.float32),(25,25)); c=(c>0)&(d>0.25)
    M=cv2.dilate(cv2.morphologyEx(c.astype(np.uint8),cv2.MORPH_CLOSE,np.ones((11,11),np.uint8)),np.ones((13,13),np.uint8))
    cv2.imwrite(f'clean/{ID}_mask.png',M*255)
    v=im.copy(); v[M>0]=(255,0,255); cv2.imwrite(f'/private/tmp/claude-501/s/718565025950/scratchpad/mask_{ID}.jpg',cv2.resize(v,(640,360)))
