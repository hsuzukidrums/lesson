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
# 12/22 fix: red/blue bigger (about 20-25% of the height each)
BOX5['wWuQ7yux0Ww']=[(36,28,560,118,'l'),(36,410,1244,590,'l'),(36,130,470,330,'l'),(770,28,1244,118,'r')]
BOX5['vUj_N58l9bM']=[(36,28,560,118,'l'),(36,185,1244,325,'l'),(36,430,1244,590,'l'),(840,28,1244,118,'r')]
_RG=[(36,28,520,118,'l'),(36,290,1244,405,'l'),(36,490,880,660,'l'),(820,28,1244,118,'r')]
BOX5['8PSOD-fpUNo']=_RG; BOX5['denudE74NHs']=_RG
FACE['8PSOD-fpUNo']=FACE['denudE74NHs']=(500,20,860,500)
_RG=[(36,28,560,118,'l'),(36,288,1244,408,'l'),(36,485,880,665,'l'),(820,28,1244,118,'r')]
BOX5['8PSOD-fpUNo']=_RG; BOX5['denudE74NHs']=_RG
BOX5['n3DLM9AJEg4']=_RG
FACE['n3DLM9AJEg4']=(500,20,860,500)
BOX5['E28MKNfo76I']=[(36,28,560,118,'l'),(36,170,1244,340,'l'),(36,440,1244,590,'l'),(820,28,1244,118,'r')]
FACE['E28MKNfo76I']=(480,0,900,440)
# Elvin Jones series: the photo inset (x>=880, y<358) is kept from the JP thumbnail
_EJ=[(36,28,600,110,'l'),(36,400,1244,590,'l'),(36,215,870,330,'l'),(36,600,880,692,'l')]
for _i in ['i7t-Rwf7_h8','U1_Yf1yeDNQ','ICTW8qGVGGA','AJEQAKr5WQw','dpo_vOpeQdQ']: BOX5[_i]=_EJ; FACE[_i]=(480,60,900,420)
BOX5['iLxlbmWSH9w']=[(36,28,620,118,'l'),(36,130,620,330,'l'),(560,410,1244,590,'r'),(700,28,1244,118,'r')]
FACE['iLxlbmWSH9w']=(100,250,700,600)
# 12/22 fix: keep text off the chin/neck (red to the bottom band, blue between neck and hands)
BOX5['E28MKNfo76I']=[(36,28,540,118,'l'),(36,425,1244,590,'l'),(36,198,1244,296,'l'),(760,28,1244,118,'r')]
BOX5['n4BkydKTeJE']=[(36,28,560,118,'l'),(36,140,570,340,'l'),(36,430,1244,590,'l'),(900,28,1244,118,'r')]
FACE['n4BkydKTeJE']=(520,0,960,440)
BOX5['fo0xpMqBt0A']=[(36,28,620,118,'l'),(36,465,1244,590,'l'),(36,185,1244,300,'l'),(900,28,1244,118,'r')]
FACE['fo0xpMqBt0A']=(460,0,960,480)
BOX5['PdOQI0OfJZs']=[(36,28,560,110,'l'),(36,470,1244,590,'l'),(36,180,560,360,'l'),(900,28,1244,118,'r')]
FACE['PdOQI0OfJZs']=(520,0,1000,480)
BOX5['eAgShJYrfAg']=[(36,28,620,118,'l'),(36,130,630,320,'l'),(36,335,630,540,'l'),(820,28,1244,118,'r')]
FACE['eAgShJYrfAg']=(500,100,900,500)
# 2026/12/23 remaining lesson videos (new58.tsv)
_SN=[(36,28,760,108,'l'),(36,114,800,256,'l'),(36,262,800,404,'l'),(36,410,760,480,'l')]
for _i in ['iTjrGx2YzoE','W9qjZjJk42Y','J-WbM_307Js','J4EAaZlRxJA','N9tGFx8-woc','tZCemrJhj80']: BOX5[_i]=_SN; FACE[_i]=(760,0,1280,500)
for _i in ['_RQoG3ZFkxw','GtKAitJrIIA','4n7NQAXPtxE','ytDzj5CsmVo','zV7nIedQeQ0','UNJygi8uOZg','0mrW-y_3VuQ','HBSa73IGKkI','XksbmrzvqVg']: BOX5[_i]=_SN; FACE[_i]=(760,0,1280,500)
BOX5['UNJygi8uOZg']=[(36,22,560,92),(36,98,590,196),(36,200,590,284),(36,620,560,700)]
BOX5['UNJygi8uOZg']=[b+('l',) for b in BOX5['UNJygi8uOZg']]
BOX5['_RQoG3ZFkxw']=[(36,28,700,108,'l'),(36,114,700,256,'l'),(36,262,700,404,'l'),(36,410,700,480,'l')]
BOX5['GtKAitJrIIA']=[(36,28,640,108,'l'),(36,114,640,256,'l'),(36,262,640,404,'l'),(36,410,640,480,'l')]
BOX5['HBSa73IGKkI']=[(36,28,720,108,'l'),(36,114,720,256,'l'),(36,262,720,404,'l'),(36,410,720,480,'l')]
# 12/23 fix (鈴木さん): snare series - no text on the snare drum. 3 lines above the snare, green in the gap between the snare and the person
_T3=[(36,20,600,80,'l'),(36,86,820,216,'l'),(36,222,820,350,'l')]
_T2=[(36,16,600,70,'l'),(36,74,800,180,'l'),(36,184,800,290,'l')]
BOX5['iTjrGx2YzoE']=_T3+[(575,372,830,440,'l')]
BOX5['W9qjZjJk42Y']=_T3+[(575,372,840,440,'l')]
BOX5['J-WbM_307Js']=_T3+[(455,362,820,430,'l')]
BOX5['J4EAaZlRxJA']=_T3+[(575,372,830,440,'l')]
BOX5['N9tGFx8-woc']=_T2+[(575,306,815,376,'l')]
BOX5['tZCemrJhj80']=_T2+[(575,505,830,585,'l')]
BOX5['iTjrGx2YzoE'][3]=(565,368,895,460,'l'); BOX5['W9qjZjJk42Y'][3]=(570,368,850,460,'l'); BOX5['J4EAaZlRxJA'][3]=(570,368,825,455,'l')
BOX5['N9tGFx8-woc'][3]=(565,300,815,385,'l'); BOX5['tZCemrJhj80'][3]=(565,505,835,592,'l')
# 12/23 (2nd fix): green goes in the top row, right of the yellow, so nothing touches the snares
def _top(y0,y1,yx,red_y,blue_y,x1):
    return [(36,y0,yx,y1,'l'),(36,red_y[0],x1,red_y[1],'l'),(36,blue_y[0],x1,blue_y[1],'l'),(yx+24,y0,x1,y1,'l')]
for _i in ['iTjrGx2YzoE','W9qjZjJk42Y','J4EAaZlRxJA']: BOX5[_i]=_top(20,84,330,(90,218),(224,350),820)
BOX5['J-WbM_307Js']=_top(20,84,330,(90,218),(224,352),820)
for _i in ['N9tGFx8-woc','tZCemrJhj80']: BOX5[_i]=_top(14,70,300,(76,182),(186,290),800)
BOX5['nNCQiMe3Tgw']=_top(20,84,330,(90,214),(218,336),720); FACE['nNCQiMe3Tgw']=(640,150,1280,600)
BOX5['xRHLrjbqwEk']=_top(20,80,330,(86,204),(208,326),740); FACE['xRHLrjbqwEk']=(640,0,1280,600)
for _i in ['iTjrGx2YzoE','W9qjZjJk42Y','J4EAaZlRxJA']: BOX5[_i]=_top(20,84,330,(90,214),(218,340),820)
for _i in ['N9tGFx8-woc','tZCemrJhj80']: BOX5[_i]=_top(14,68,300,(72,174),(178,280),800)
BOX5['xRHLrjbqwEk']=_top(16,72,330,(76,174),(178,270),740)
# 12/23 cymbal series: keep text off the featured cymbals
BOX5['_RQoG3ZFkxw']=[(36,20,560,90,'l'),(36,96,720,232,'l'),(36,238,720,374,'l'),(36,380,720,450,'l')]
BOX5['GtKAitJrIIA']=[(36,20,560,80,'l'),(36,86,650,196,'l'),(36,200,650,310,'l'),(36,316,650,376,'l')]
BOX5['4n7NQAXPtxE']=_top(20,78,330,(82,182),(186,286),680)
BOX5['ytDzj5CsmVo']=_top(20,88,330,(94,236),(242,384),640)
BOX5['zV7nIedQeQ0']=_top(20,80,330,(86,190),(194,296),770)
BOX5['0mrW-y_3VuQ']=_top(20,80,330,(86,188),(192,290),900)
BOX5['HBSa73IGKkI']=[(36,20,560,90,'l'),(36,96,640,232,'l'),(36,238,640,374,'l'),(36,380,640,450,'l')]
BOX5['XksbmrzvqVg']=[(36,20,560,84,'l'),(36,90,630,206,'l'),(36,212,630,328,'l'),(36,334,630,392,'l')]
BOX5['GtKAitJrIIA']=[(36,20,560,80,'l'),(36,86,600,196,'l'),(36,200,600,310,'l'),(36,316,600,376,'l')]
# 12/23 top row starts at y=28 (28px margin), so the yellow/green row is not shrunk
for _i in ['iTjrGx2YzoE','W9qjZjJk42Y','J4EAaZlRxJA']: BOX5[_i]=_top(28,90,330,(94,216),(220,340),820)
BOX5['J-WbM_307Js']=_top(28,90,330,(94,218),(222,350),820)
BOX5['nNCQiMe3Tgw']=_top(28,90,330,(94,214),(218,336),720)
for _i in ['N9tGFx8-woc','tZCemrJhj80']: BOX5[_i]=_top(28,84,300,(88,186),(190,284),800)
BOX5['xRHLrjbqwEk']=_top(28,84,330,(88,180),(184,272),740)
BOX5['zV7nIedQeQ0']=_top(28,88,330,(92,192),(196,296),770)
BOX5['0mrW-y_3VuQ']=_top(28,88,330,(92,190),(194,290),900)
BOX5['4n7NQAXPtxE']=_top(28,90,330,(94,190),(194,290),680)
BOX5['ytDzj5CsmVo']=_top(28,92,330,(96,236),(240,384),640)
BOX5['GtKAitJrIIA']=[(36,28,330,90,'l'),(36,94,590,204,'l'),(36,208,590,318,'l'),(354,28,740,90,'l')]
