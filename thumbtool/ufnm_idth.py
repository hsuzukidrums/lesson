import sys,cv2,numpy as np
from PIL import Image
sys.argv=['x','/tmp/none']
src=open('../gh_lesson/thumbtool/idth_run.py').read()
L=src.split('\n'); ns={'__name__':'idth'}
exec('import sys,os,cv2,numpy as np,make,uharfbuzz as hb,freetype\nfrom PIL import Image\n'+'\n'.join(L[19:62]),ns)
import make
R=(228,16,24); B=(20,60,230); Y=(255,236,0); G=(40,220,60); W=(255,255,255); K=(0,0,0)
BOX=[((36,40,640,115),(Y,K),False),((36,165,700,385),(R,W),True),((36,395,860,570),(B,W),True),((36,585,680,662),(G,W),False)]
TX={'id':['JAZZ TINGKAT LANJUT','SOLO DRUM','MUSIKAL','TEORI BERKLEE'],
    'th':['แจ๊สขั้นสูง','โซโล่กลอง','ให้มีดนตรี','ทฤษฎีเบิร์กลี']}
ID='UfnM6pC8Gl8'; out='../gh_lesson/en_thumbs/'
for lang,ws in TX.items():
    img=Image.open(f'clean/{ID}.png').convert('RGBA')
    for (box,st,big),t in zip(BOX,ws):
        if lang=='th': ns['render_th'](img,t,box,st,'l')
        else: make.render(img,t,lang,box,st,'l',big,0)
    img.convert('RGB').save(out+f'v7/{ID}_{lang}.jpg',quality=92)
ims=[cv2.imread(out+f) for f in [f'{ID}_en.jpg',f'v7/{ID}_id.jpg',f'v7/{ID}_th.jpg']]
for im,l in zip(ims,['en','id','th']): cv2.putText(im,l,(8,30),0,1,(0,255,255),2)
cv2.imwrite(out+f'check_{ID}_idth.jpg',cv2.resize(np.hstack(ims),None,fx=0.5,fy=0.5),[cv2.IMWRITE_JPEG_QUALITY,90])
