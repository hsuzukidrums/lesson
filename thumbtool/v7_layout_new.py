# layouts for videos added after 2026/12/22 (read by gen5.py). (x0,y0,x1,y1,align): yellow, red, blue, green
def L(xr,x0=36):   # text column on the left, person on the right
    return [(x0,30,xr,130,'l'),(x0,140,xr,330,'l'),(x0,336,xr,526,'l'),(x0,534,xr,624,'l')]
def R(xl,x1=1244): # text column on the right, person on the left (green stays above the time label)
    return [(xl,30,x1,124,'r'),(xl,130,x1,310,'r'),(xl,316,x1,496,'r'),(xl,502,x1,586,'r')]
BOX5={'wWuQ7yux0Ww':[(36,28,560,118,'l'),(36,124,575,330,'l'),(36,440,860,590,'l'),(770,28,1244,118,'r')]}
FACE={'wWuQ7yux0Ww':(440,40,840,480)}
BOX5.update({
 'AmXNht1-MT8':[(36,28,520,118,'l'),(36,370,880,510,'l'),(36,520,880,660,'l'),(830,28,1244,118,'r')],
 'TN2NyDjVIyE':[(36,28,760,118,'l'),(36,190,1244,360,'l'),(36,380,860,520,'l'),(36,530,860,630,'l')],
 'zMgzDOLfdWI':[(36,28,520,110,'l'),(36,120,520,290,'l'),(790,60,1244,220,'r'),(790,230,1244,320,'r')],
 'A-k7QjwW_ZE':[(36,28,580,118,'l'),(36,130,580,300,'l'),(36,310,580,420,'l'),(36,430,580,520,'l')],
})
FACE.update({'AmXNht1-MT8':(500,20,820,360),'TN2NyDjVIyE':(300,100,900,500),'zMgzDOLfdWI':(520,40,800,340),'A-k7QjwW_ZE':(580,60,920,440)})
BOX5['vUj_N58l9bM']=[(36,28,560,118,'l'),(36,440,880,580,'l'),(36,230,500,340,'l'),(840,28,1244,118,'r')]
FACE['vUj_N58l9bM']=(500,20,880,440)
