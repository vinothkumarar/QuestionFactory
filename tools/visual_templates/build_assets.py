"""Build original, deterministic pilot assets. Run locally with Pillow."""
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import math
OUT=Path(__file__).parent
FONT='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
def canvas(w,h):
    im=Image.new('RGB',(w,h),'white')
    return im,ImageDraw.Draw(im)
def txt(d,xy,s,size=30,anchor='mm',color='#172134'):
    d.text(xy,s,font=ImageFont.truetype(FONT,size),fill=color,anchor=anchor)
def write(im,name):
    im.save(OUT/(name+'.png'),optimize=True)
# Maths: four number-line representations; independent labels I-IV.
im,d=canvas(1000,730)
for ix,(lab,left,right) in enumerate([('I',False,True),('II',True,True),('III',True,False),('IV',False,False)]):
    y=105+ix*170
    txt(d,(65,y),lab,32)
    d.line([(150,y),(915,y)],fill='#172134',width=4)
    d.polygon([(915,y),(899,y-9),(899,y+9)],fill='#172134')
    d.polygon([(150,y),(166,y-9),(166,y+9)],fill='#172134')
    for j in range(-3,4):
        x=530+j*110;d.line([(x,y-8),(x,y+8)],fill='#172134',width=3)
        txt(d,(x,y+33),str(j),24)
    a,b=530-110*1.5,530+110*2.5
    d.line([(a,y),(b,y)],fill='#2259a9',width=8)
    for x,closed in [(a,left),(b,right)]:
        d.ellipse((x-11,y-11,x+11,y+11),fill='#2259a9' if closed else 'white',outline='#2259a9',width=4)
    txt(d,(a,y-32),'-3/2',24)
    txt(d,(b,y-32),'5/2',24)
write(im,'closed-interval')
# Physics: true isotherm, P*V = 200 kPa L.
im,d=canvas(1000,700)
X=lambda v:135+(v-0)*160
Y=lambda p:590-p*4.1
d.line([(X(0),Y(0)),(X(5),Y(0))],fill='#172134',width=4)
d.line([(X(0),Y(0)),(X(0),Y(130))],fill='#172134',width=4)
for v in [1,2,3,4,5]:
    x=X(v);d.line([(x,Y(0)-7),(x,Y(0)+7)],fill='#172134',width=3);txt(d,(x,Y(0)+30),str(v),25)
for p in [25,50,75,100,125]:
    y=Y(p);d.line([(X(0)-7,y),(X(0)+7,y)],fill='#172134',width=3);txt(d,(X(0)-13,y),str(p),25,'rm')
txt(d,(540,660),'Volume V (L)',30)
txt(d,(14,33),'P (kPa)',29,'la')
pts=[(X(v),Y(200/v)) for v in [2+i/100 for i in range(201)]]
d.line(pts,fill='#2259a9',width=6)
for v,p,lab in [(2,100,'A'),(4,50,'B')]:
    x,y=X(v),Y(p)
    d.line([(X(0),y),(x,y),(x,Y(0))],fill='#98a5b5',width=2)
    d.ellipse((x-7,y-7,x+7,y+7),fill='#2259a9')
    txt(d,(x+18,y-26),lab,30)
# directional arrow tangent to curve
x,y=X(3.15),Y(200/3.15)
d.polygon([(x+17,y+7),(x-9,y+1),(x+1,y-17)],fill='#2259a9')
txt(d,(620,100),'Isothermal expansion',32)
write(im,'pv-isothermal')
# Chemistry: 2-methylbutane, labels P, S, T on carbon centres.
im,d=canvas(1000,540)
nodes={'left':(160,300),'center':(380,300),'top':(380,110),'right':(610,300),'end':(840,300)}
for a,b in [('left','center'),('center','top'),('center','right'),('right','end')]:
    x,y=nodes[a];xx,yy=nodes[b];d.line([(x,y),(xx,yy)],fill='#172134',width=5)
for node,label,typ in [('left','CH₃','P'),('center','CH','T'),('top','CH₃','P'),('right','CH₂','S'),('end','CH₃','P')]:
    x,y=nodes[node]
    d.rounded_rectangle((x-66,y-40,x+66,y+40),radius=12,fill='white',outline='#172134',width=3)
    txt(d,(x,y),label,41)
    txt(d,(x+96,y) if node=='top' else (x,y+70),typ,32,color='#2259a9')
txt(d,(500,475),'P, S and T mark groups of hydrogen atoms.',28)
write(im,'alkane-hydrogen-sites')
# Aptitude prototype, original sequence with 90-degree clockwise rotation, no live binding.
im,d=canvas(1000,340)
for i,direction in enumerate([0,1,2,3]):
    x=140+240*i;y=170
    d.rounded_rectangle((x-88,y-88,x+88,y+88),radius=12,outline='#172134',width=4)
    if i==3:txt(d,(x,y),'?',55);continue
    pts=[(-12,48),(12,48),(12,-5),(30,-5),(0,-48),(-30,-5),(-12,-5)]
    a=direction*math.pi/2
    d.polygon([(x+px*math.cos(a)-py*math.sin(a),y+px*math.sin(a)+py*math.cos(a)) for px,py in pts],fill='#2259a9')
write(im,'aptitude-rotation')
