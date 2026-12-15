"""Illustrated locations on a shared 360 x 640 stage."""
from math import sin, cos, pi
from random import Random
from PIL import Image, ImageDraw, ImageFilter, ImageColor
import art2 as a
from openings import tint_table
from art2 import line, poly, box, e, mix, K, Y, T, W, O, P

_cache = None
_bulbs = [(x, 36+33*sin((x+3)*pi/360)) for x in range(7,365,29)]

def grad(rect, *colors):
    x,y,r,b = a.coord(rect)
    strip = Image.new("RGB", (1,len(colors)))
    strip.putdata([ImageColor.getrgb(c) for c in colors])
    a.im.paste(strip.resize((r-x,b-y), Image.Resampling.BILINEAR), (x,y))

def glow(x,y,r,color,alpha):
    radius = round(r*a.z)
    mask = Image.radial_gradient("L").point(lambda n: int(alpha*(1-n/255)**2))
    mask = mask.resize((2*radius,2*radius))
    a.im.paste(color,(round(x*a.z)-radius,round(y*a.z)-radius,
                      round(x*a.z)+radius,round(y*a.z)+radius),mask)

def star(x,y,s,c):
    poly([x,y-s,x+.2*s,y-.2*s,x+s*.72,y,x+.2*s,y+.2*s,
          x,y+s,x-.2*s,y+.2*s,x-s*.72,y,x-.2*s,y-.2*s],c)

def backdrop():
    rng=Random(251)
    grad([0,0,360,640],"#101535","#10396b","#12668a","#163964","#090e36")
    glow(331,212,190,"#1af2de",150)
    for x in range(2,360,18):
        line([x,0,x,428],"#174e74",.45)
    # Ceiling and the reflected LED strip.
    poly([0,0,360,0,360,12,0,71],"#0b1534")
    line([0,71,360,12],"#156090",5)
    line([0,70,360,11],"#48d9e2",1)
    # City lights through the bedroom window.
    box([215,148,365,362],"#0e2246",K,3,7)
    grad([224,157,360,348],"#293881","#2672ab","#43cccd","#f29b98")
    e(302,190,18,18,"#fff2d0")
    e(309,184,17,17,"#2a5297")
    glow(298,192,55,"#ffe6b2",65)
    for _ in range(35):
        x,y=rng.randrange(228,358),rng.randrange(160,239)
        e(x,y,.55,.55,"#9eeefa")
    star(247,182,4,W)
    star(335,210,3,T)
    for layer,col in enumerate(["#215e91","#223469","#192348"]):
        for x in range(225,360,20):
            h=rng.randrange(223,268)+22*layer
            box([x,h,x+20,348],col)
            for yy in range(h+4,345,8):
                for xx in range(x+3,x+18,6):
                    if rng.random()<.35: box([xx,yy,xx+2,yy+3],rng.choice([Y,"#6dd9dc","#fc9178"]))
    for x in [223,272,352]:line([x,155,x,353],"#102646",5)
    line([221,226,360,226],"#102646",5)
    box([207,347,360,359],"#315673",K,2,2)
    line([211,349,360,349],"#82eded",1)
    # Sweeping string lights.
    points=[]
    for x in range(-3,370,4):
        points += [x,29+33*sin((x+3)*pi/360)]
    line(points,K,1.8)
    for x,bulb_y in _bulbs:
        y=bulb_y-7
        line([x,y,x,y+5],K,1.6)
        c=rng.choice(["#ffc160","#ff7989","#78ffed"])
        glow(x,y+7,15,c,120)
        e(x,y+7,2.8,3.7,c)
        e(x-.7,y+6.5,.9,1.5,W)
    # Recessed door, amber trim, warm hall.
    glow(86,245,205,"#fe894e",100)
    box([9,132,192,440],"#122540",K,2,6)
    box([13,135,188,438],"#81445c",K,2,4)
    box([17,139,184,438],"#e98152","#ffb451",1.2,3)
    grad([21,143,180,437],"#fff6ba","#ffd671","#ffac4d","#f97442")
    line([20,437,20,142,180,142,180,437],"#fff4ae",2)
    poly([21,144,47,168,47,412,21,437],"#e2743f")
    poly([180,144,155,166,155,412,180,437],"#ffce60")
    poly([21,144,180,144,155,166,47,168],"#ffb54e")
    line([47,411,47,168,155,166,155,412],"#ffdc6f",1.1)
    for x in [53,63,73,83,93,103,113,123,133,143]:
        line([x,170,x,408],"#ffcb67",.7)
    for y in [186,261,336]:
        box([26,y,39,y+44],"#af513b","#f39349",1.1)
        box([29,y+5,36,y+39],"#d2643d")
    poly([21,437,47,411,155,411,180,437],"#ffc66d")
    glow(103,230,145,"#ffe890",200)
    glow(93,161,73,"#fff7b8",176)
    # Wood boards and cast light.
    grad([0,437,360,640],"#793954","#a04c51","#572d52","#231a44")
    box([186,422,360,438],"#15213f",K,2)
    line([187,423,360,423],"#378699",1.3)
    poly([20,437,180,437,311,640,0,640,0,484],"#df774d")
    poly([20,437,180,437,218,493,0,493,0,484],"#ffa94d")
    for x in range(-700,1200,119):
        line([mix(x,101,203/305),437,x,640],"#803850",1.3)
    for y in [446,461,484,515,560,620]:
        line([0,y,360,y],"#612944",1.1)
        line([0,y+1.4,360,y+1.4],"#eb8961",.45)
    for i in range(130):
        x,y=rng.randrange(360),rng.randrange(438,640)
        line([x,y,x+rng.randrange(3,25),y],rng.choice(["#ba584e","#e4815f"]),.45)
    # Tufted concentric rug.
    for w,h,c in [(201,72,"#301734"),(198,68,"#ee7956"),(194,65,"#973250"),
                  (180,58,"#ffac68"),(173,55,"#c34655"),(157,48,"#862757"),
                  (139,41,"#af3b56"),(115,34,"#8a2a54")]:
        e(190,555,w,h,c)
    for i in range(48):
        u=i*pi/24
        x,y=190+187*cos(u),555+61*sin(u)
        poly([x-6,y,x,y-2,x+6,y,x,y+2],"#ffbe72")
    glow(180,42,66,"#57eaff",120)

def floor_grid(near, far, seam):
    """Keep the same floor line under the actors at every location."""
    grad([0,428,360,640],far,near)
    for x in range(-720,1081,100):
        line([mix(155,x,.23),428,x,640],seam,1.2)
    for y in [429,445,467,498,544,610]:
        line([0,y,360,y],seam,1.3)


def rooftop():
    rng=Random(52)
    grad([0,0,360,430],"#101746","#443472","#dc5983","#ffad65","#ffcba1")
    for _ in range(80):
        x,y=rng.randrange(360),rng.randrange(175)
        e(x,y,.6,.6,"#ffcfbc")
    glow(280,183,100,"#ffa26f",220)
    e(280,183,33,33,"#ffe2a9")
    for x,y in [(10,168),(50,155),(276,198),(308,211)]:
        e(x,y,31,2,"#ffa587")
        e(x-18,y-4,13,3,"#ffa587")
    for level,col in enumerate(["#a84e74","#613e70","#252954"]):
        for x in range(-6,360,23):
            y=rng.randint(221,276)+level*47
            box([x,y,x+24,428],col)
            if rng.random()<.4:
                box([x+5,y-9,x+17,y],col)
                line([x+10,y-23,x+10,y],col,1)
                e(x+10,y-23,1,1,P)
            for j in range(y+6,425,10):
                for k in [x+4,x+10,x+16]:
                    if rng.random()<.37:
                        box([k,j,k+2,j+3],rng.choice([Y,"#ff9670","#97dce9"]))
    for x in range(0,361,36):
        line([x,343,x,425],K,4)
    box([0,337,360,345],K)
    line([0,337,360,337],"#ffae86",1.6)
    box([0,407,360,428],"#483256",K,2)
    floor_grid("#161e48","#885573","#48294f")
    for x in range(-14,370,44):
        e(x,418,3,3,"#ff936c")
        glow(x,418,20,"#ff977c",150)


def gym():
    grad([0,0,360,430],"#10182f","#274459","#678185")
    for x in range(-22,361,66):
        poly([x,0,x+36,0,x-12,56,x-49,56],"#233248")
    for y in (61,139):
        line([0,y,360,y],K,8)
        line([0,y,360,y],"#b6faff",3)
    # Back-lit mirrors with a racing stripe.
    for x in (-47,72,191,310):
        box([x,153,x+118,398],"#5b92a2",K,3,6)
        poly([x+5,296,x+113,158,x+113,191,x+5,329],"#79b1bb")
        line([x+5,343,x+113,205],"#96c5c5",4)
    for y,c in [(307,O),(325,Y)]:
        line([0,y,360,y],c,10)
    floor_grid("#142339","#384960",K)
    for x in (11,174,337):
        box([x-4,185,x+4,430],"#354354",K,2,2)
        for y in range(192,419,16):
            e(x,y,1.7,1.7,"#9ab6c6")
        box([x-10,426,x+10,434],K,r=3)
    # Rack of colour-coded weight plates and a chrome bar.
    for x in (10,341):
        for y,c in [(265,P),(319,T),(377,Y)]:
            e(x,y,24,24,c,K,3)
            e(x,y,17,17,None,K,1)
            e(x,y,7,7,"#bedbea",K,3)
    line([0,189,360,189],K,9)
    line([0,188,360,188],"#dcf5fa",3)
    for x in (24,317):
        for i in range(3):
            h=27-i*5
            box([x+i*9,189-h,x+i*9+10,189+h],["#ea5465","#fd8852",Y][i],K,2,3)
    for dx in (0,9):
        line([dx,551,144+dx,551,186+dx,593],"#fb9e3b",3)


def classroom():
    grad([0,0,360,430],"#db9a68","#ffde98","#ffcb88","#a76b5e")
    box([0,319,360,428],"#82504a")
    for x in range(0,360,20):
        line([x,319,x,428],"#6c4243",1)
    box([10,126,350,340],"#a05a39","#502f38",3,5)
    grad([19,135,341,331],"#153a45","#206363","#337671")
    # Five chalk staff lines, a scale and a small geometry exercise.
    for y in range(164,200,7):
        line([35,y,320,y],"#93b8ae",1)
    for i,step in enumerate([0,1,2,1,3,5,4,6,5,7]):
        x,y=48+i*28,192-step*3.5
        e(x,y,5,3.3,W)
        line([x+4,y,x+4,y-19],W,1.5)
    line([235,235,235,294,314,294,235,235],"#f8c982",1.6)
    line([235,283,246,283,246,294],"#f8c982",1.6)
    box([6,331,354,345],"#c37342","#602e32",2,2)
    box([148,326,170,330],W,r=1)
    box([290,321,323,331],"#d58a4b",K,1,3)
    e(180,34,26,26,W,"#744438",4)
    for i in range(12):
        e(180+18*cos(i*pi/6),34+18*sin(i*pi/6),1,1,K)
    line([170,27,180,34,191,22],K,2)
    floor_grid("#9c5e49","#e29b62","#8a533c")
    for x in (-68,237):
        for leg in (x+10,x+119):
            line([leg,395,leg,448],K,6)
        box([x,382,x+130,399],"#f69e48","#753e34",2,4)
        for i,c in enumerate((T,P,Y)):
            box([x+38+i*3,374-i*8,x+95+i*3,382-i*8],c,K,1,2)
    glow(10,150,140,"#ffd98f",97)


def speaker(x,y):
    box([x-38,y-62,x+38,y+62],"#1d1b36","#0d1024",3,6)
    for dy,r in [(-34,15),(20,31)]:
        for radius,col in [(r,"#060b22"),(r*.89,"#595781"),(r*.81,"#242443"),
                           (r*.48,"#33314e"),(r*.33,"#101024")]:
            e(x,y+dy,radius,radius,col)
        e(x-3,y+dy-3,r*.14,r*.1,"#6a7096")
    e(x+28,y-50,1.8,1.8,T)


def studio():
    grad([0,0,360,430],"#1c1935","#734562","#392347")
    for x in range(0,361,36):
        for y in range(0,360,36):
            box([x,y,x+35,y+35],"#281f40")
            for k in range(4,35,8):
                if (x+y)%72:
                    line([x+2,y+k,x+33,y+k],"#423256",3)
                else:
                    line([x+k,y+2,x+k,y+33],"#423256",3)
    box([60,138,300,302],"#0d1937",K,5,9)
    for x in range(73,291,4):
        h=3+abs(sin(.21*x)*cos(x*.042))*41
        line([x,214-h,x,214+h],T,2)
    line([182,152,182,286],P,1)
    for x in (41,319):
        speaker(x,224)
        glow(x,226,68,"#ce4f7c",45)
    box([0,338,360,428],"#522840")
    floor_grid("#291835","#7f4452","#4a2735")
    poly([16,295,344,295,360,348,0,348],"#434062",K,3)
    for x in range(24,339,12):
        for y in (305,314):
            e(x,y,3,3,T if x%36 else O,K,1)
        line([x,321,x,341],K,2)
        y=331+7*sin(x)
        box([x-4,y-2,x+4,y+2],W)
    box([0,349,360,362],"#ce704e",K,2)
    for x in (28,332):
        line([x,362,x,433],K,9)
    for y in (26,34):
        line([0,y,360,y],P,2)
    glow(185,31,112,"#fe538e",102)


def cafe():
    grad([0,0,360,430],"#472441","#8b4443","#ef9d59")
    for y in range(0,425,19):
        line([0,y,360,y],"#703d43",1)
        for x in range(24*(y%2),360,48):
            line([x,y,x,y+19],"#703d43",1)
    box([11,125,175,374],"#66393b",K,3,7)
    grad([18,132,168,368],"#5d879f","#ffc890","#f99364")
    for x in (66,119):
        line([x,130,x,369],"#66393b",4)
    line([15,236,172,236],"#66393b",5)
    for x in (38,182,322):
        line([x,0,x,30],K,2)
        e(x,47,9,12,W)
        poly([x-7,24,x+7,24,x+25,48,x-25,48],"#382638",K,2)
        line([x-24,48,x+24,48],Y,2)
        glow(x,54,52,"#ffbd64",164)
    for y in (202,275):
        box([194,y,360,y+10],"#ac6542",K,2)
        for i,c in enumerate((W,T,Y,P)):
            x=201+39*i
            e(x+22,y-14,8,7,None,c,3)
            box([x,y-27,x+23,y],c,"#622e34",1,5)
            e(x+11,y-25,10,3,"#6b362b",W,1)
    box([0,324,360,428],"#5a353a")
    for x in range(0,360,14):
        box([x,329,x+10,423],"#965339",r=3)
    box([0,308,360,328],"#eca368",K,2)
    floor_grid("#783648","#d37a4d","#6c3542")
    for x in (13,330):
        e(x,454,28,5,K)
        line([x,385,x,452],K,8)
        e(x,385,45,8,"#ecaa67",K,2)


def arcade():
    grad([0,0,360,430],"#101243","#502877","#161e4a")
    for y in (31,40,130):
        line([0,y,360,y],P if y==40 else T,2)
    for x,c in [(-16,P),(116,T),(248,Y)]:
        box([x,145,x+124,425],"#2f214b",K,4,7)
        box([x+5,150,x+119,184],c,K,2,5)
        for dx in (26,62,98):
            star(x+dx,167,12,W)
        grad([x+10,195,x+115,297],"#132049","#48266a")
        for j in range(3):
            for k in range(5):
                xx=x+17+20*k
                yy=205+j*14
                box([xx,yy,xx+11,yy+7],(P,Y,T)[j],r=1)
        e(x+60,261,3,3,W)
        box([x+32,285,x+65,289],W,r=2)
        box([x-2,300,x+126,334],"#5a448b",K,2,4)
        line([x+25,300,x+25,317],K,4)
        e(x+25,300,8,8,P,K,1)
        for k in range(3):
            e(x+68+17*k,316,6,4,(Y,P,T)[k],K,1)
        box([x+48,354,x+80,389],K,c,2,4)
        glow(x+62,160,70,c,103)
    floor_grid("#0c163d","#582575","#b349b3")
    for x in range(0,360,60):
        star(x,517+13*sin(x),5,T)


def stage():
    grad([0,0,360,430],"#150e31","#512062","#ac3269","#321551")
    for x in range(0,365,15):
        h=147+76*cos(x*.038)+44*sin(x*.22)
        for y in range(401,int(410-h),-10):
            box([x,y,x+11,y+6],P if y<265 else "#863481",r=1)
    for x in (16,344):
        for y in range(0,388,30):
            line([x-12,y,x+12,y+30,x+12,y,x-12,y+30,x-12,y],"#8271a7",2)
        for y in (278,404):
            speaker(x,y)
    floor_grid("#17103b","#742d74","#452057")
    for y in (31,52):
        line([0,y,360,y],K,5)
    for x in range(36,361,48):
        box([x-12,26,x+12,59],K,r=5)
        c=T if x%96==36 else P
        e(x,55,10,6,c)
        glow(x,57,37,c,186)
        e(x,474,17,5,c)
        glow(x,474,32,c,110)
    e(108,449,117,15,"#99447a","#f9899b",1)


_SETS = dict(bedroom=backdrop, rooftop=rooftop, gym=gym, classroom=classroom,
             studio=studio, cafe=cafe, arcade=arcade, stage=stage)
ENVIRONMENTS = frozenset(_SETS)


def room(t, power=0.0, environment='bedroom', palette=None):
    """Draw the room at time t in seconds, with party lighting from 0 to 1."""
    global _cache
    if not isinstance(environment,str) or environment not in ENVIRONMENTS:
        raise ValueError(f"Unknown environment: {environment!r}")
    key=(environment,palette,a.z,a.im.size)
    if _cache is None or _cache[0] != key:
        _SETS[environment]()
        if palette is not None:
            a.im.paste(a.im.point(tint_table(palette)))
        _cache=(key,a.im.copy())
    else:
        a.im.paste(_cache[1])
    power=max(0.0,min(1.0,power))
    if power>0:
        layer=Image.new("RGBA",(360,640))
        pen=ImageDraw.Draw(layer)
        for i,color in enumerate([(0,248,255),(255,37,148),(158,83,255),(255,223,77)]):
            x=180+505*sin(t*1.97+i*pi/2)
            w=42+25*cos(2.7*t+i)
            pen.polygon([(180,39),(x-w,640),(x+w,640)],color+(int(power*79),))
            pen.ellipse([x-65,514,x+67,547],color+(int(power*125),))
        # A soft pulse every half second, with a slight ripple down the cable.
        for i,(x,y) in enumerate(_bulbs if environment=='bedroom' else ()):
            pulse=(1+cos(4*pi*t-.24*(i-6)))/2
            r=4+3*pulse
            pen.ellipse([x-r,y-r,x+r,y+r],(255,248,200,round(power*(25+105*pulse))))
        layer=layer.filter(ImageFilter.GaussianBlur(3)).resize(a.im.size,Image.Resampling.NEAREST)
        a.im.paste(layer,(0,0),layer)
    if environment not in ('bedroom','stage'):
        return
    line([180,0,180,28],K,2)
    e(180,37,25,25,"#1e316c",K,2)
    colors=[ImageColor.getrgb(c) for c in ("#3564ac","#68d7e1","#f5ffe2","#9e9fee","#786cd4","#43b9da")]
    # Blend toward a rotating palette so a fade never reverses the spin.
    offset=int(t*5)%len(colors)
    palette=[tuple(round(mix(u,v,power)) for u,v in zip(c,colors[(n+offset)%len(colors)]))
             for n,c in enumerate(colors)]
    for j in range(-3,4):
        for i in range(-3,4):
            if i*i+j*j>11:continue
            x,y=180+i*6.4,37+j*6.4
            color=palette[(i+j*2)%len(palette)]
            box([x-2.8,y-2.8,x+2.8,y+2.8],color,r=.8)
    star(166,26,6+power*3*sin(t*13),W)
    star(196,51,3+power*2*cos(t*13),W)

