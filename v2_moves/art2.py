from PIL import Image,ImageDraw,ImageFont
from math import *
from functools import lru_cache
from pathlib import Path
import re
K='#161534'; Y='#ffce48'; O='#ff8842'; W='#fff4cd'; H='#a04536'; T='#21d3cc'; S='#f89756'; L='#ffb572'; P='#ff437c'
z=4
im=d=None
origin=(0,0)
font=str(Path(__file__).resolve().parents[1] / 'assets' / 'Anton-Regular.ttf')
def init(scale=4):
 global z,im,d,origin
 z=scale;origin=(0,0);im=Image.new('RGB',(360*z,640*z));d=ImageDraw.Draw(im)
def coord(q):return tuple(round(i*z+origin[j%2]) for j,i in enumerate(q))
def mix(a,b,t):return a+(b-a)*t
def smooth(a,b,t):
 v=min(1,max(0,(t-a)/(b-a)))
 return v*v*(3-2*v)
def line(q,c,w=2):
 d.line(coord(q),c,width=max(1,round(w*z)),joint='curve')
def poly(q,c,b=None,w=2):
 if c:d.polygon(coord(q),c)
 if b:line(list(q)+list(q[:2]),b,w)
def box(q,c,b=None,w=2,r=0):
 d.rounded_rectangle(coord(q),round(z*r),c,b,round(z*w))
def e(x,y,w,h,c,b=None,l=2):
 d.ellipse(coord([x-w,y-h,x+w,y+h]),c,b,round(l*z))
def joint(q,c,w):
 for col,width in ((K,w+5),(c,w)):
  line(q,col,width)
  for x,y in zip(q[::2],q[1::2]):e(x,y,width/2,width/2,col)
@lru_cache(None)
def face(n):return ImageFont.truetype(font,n)
def words(x,y,txt,n,c,b=None,th=0):
 d.text(coord([x,y]),txt,font=face(round(n*z)),fill=c,anchor='mm',stroke_width=round(th*z),stroke_fill=b)
def layer(callback,x,y,angle=0,scale=1,size=240):
 global im,d,origin
 old=im,d,origin
 if abs(angle)<=.02 and abs(scale-1)<=.001 and im.mode=='RGB':
  origin=coord([x,y])
  try:callback()
  finally:im,d,origin=old
  return
 n=round(size*z/2)*2
 im=Image.new('RGBA',(n,n));d=ImageDraw.Draw(im);origin=(n//2,n//2)
 callback()
 piece=im
 im,d,origin=old
 if abs(angle)>.02:piece=piece.rotate(angle,Image.Resampling.BICUBIC,expand=True)
 if abs(scale-1)>.001:piece=piece.resize((max(1,round(piece.width*scale)),max(1,round(piece.height*scale))),Image.Resampling.BICUBIC)
 px,py=coord([x,y]);p=(px-piece.width//2,py-piece.height//2)
 if im.mode=='RGB':im.paste(piece,p,piece)
 else:im.alpha_composite(piece,p)
@lru_cache(maxsize=256)
def _curves(s):
 tokens=re.findall(r'[MLQCZ]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?',s)
 q=[];i=0;cmd='M'
 while i<len(tokens):
  if tokens[i].isalpha():cmd=tokens[i];i+=1
  if cmd=='Z':q.extend(q[:2]);continue
  n={'M':2,'L':2,'Q':4,'C':6}[cmd]
  vals=list(map(float,tokens[i:i+n]));i+=n
  if n==2:q+=vals;continue
  a,b=q[-2:]
  for j in range(1,15):
   u=j/14;v=1-u
   if n==4:
    x,y,f,g=vals;q.extend((v*v*a+2*u*v*x+u*u*f,v*v*b+2*u*v*y+u*u*g))
   else:
    x,y,f,g,h,k=vals;q.extend((v**3*a+3*u*v*v*x+3*v*u*u*f+u**3*h,v**3*b+3*u*v*v*y+3*v*u*u*g+u**3*k))
 return q
def path(svg_string,fill,stroke=None,width=2):
 q=_curves(svg_string.strip())
 if fill:d.polygon(coord(q),fill)
 if stroke:line(q,stroke,width)

