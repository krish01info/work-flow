"""Repeatable poses for the headphone-wearing son."""
from art2 import *
from math import sin, cos, pi


MOVES = frozenset((
    "nod", "glance", "shock", "laugh", "hide", "film", "freeze",
    "double_take", "duck", "peek", "lean_in", "recoil", "shake_head", "shrug",
    "bounce", "sway", "headbang", "tap", "selfie", "text", "clutch",
))
EXPRESSIONS = frozenset((
    "bliss", "stern", "curious", "startled", "laughing",
    "nervous", "smug", "angry", "sleepy", "deadpan",
))


def son(t, moves, expression=None):
    """Blend movement cues and optionally replace the default facial acting."""
    if expression is not None and (not isinstance(expression, str) or expression not in EXPRESSIONS):
        raise ValueError(f"Unknown son expression: {expression!r}")

    def pose(name):
        return moves.get(name, (0, 0))

    groove, _ = pose("nod")
    glance, gtime = pose("glance")
    drop, stime = pose("shock")
    joy, _ = pose("laugh")
    hide, htime = pose("hide")
    film, ftime = pose("film")
    freeze, _ = pose("freeze")
    take, take_time = pose("double_take")
    duck, duck_time = pose("duck")
    peek, peek_time = pose("peek")
    lean, _ = pose("lean_in")
    recoil, recoil_time = pose("recoil")
    shake, shake_time = pose("shake_head")
    shrug, _ = pose("shrug")
    bounce, _ = pose("bounce")
    rock, _ = pose("sway")
    bang, _ = pose("headbang")
    tap, tap_time = pose("tap")
    selfie, _ = pose("selfie")
    text, text_time = pose("text")
    clutch, _ = pose("clutch")
    beat = 4*pi*t
    # Local beats of acting are measured from cue onset. Dance steps use song time.
    second_look = take * (smooth(.32,.47,take_time) - smooth(.54,.70,take_time))
    shake_side = shake*sin(17*shake_time)
    crouch = duck*(1+.15*(1-smooth(.18,.42,duck_time)))
    rise = peek*smooth(.15,.68,peek_time)
    flinch = recoil*(1-smooth(.24,.57,recoil_time))
    lift = bounce*(1.6 - 15*abs(sin(beat/2)))
    slam = bang*sin(beat-.5)
    press = tap*max(0, cos(4*pi*tap_time))**3
    typing = text*sin(27*text_time)
    turn = min(1, glance+drop+hide+film+freeze+take+duck+peek+lean+recoil
               +shake+shrug+tap+selfie+text+clutch)
    nod = groove*sin(beat) + joy*(sin(beat)+0.57*sin(2*beat-0.3)) + slam
    sway = (groove+joy+rock*1.65)*sin(beat/2)
    jump = glance*(1-smooth(0.14,0.39,gtime)) + drop*(1-smooth(0.12,0.4,stime))
    tremor = hide*sin(38*htime)
    blink = glance*max(0, 1-abs(gtime%2.8-0.93)/0.089)
    body_x = 268 + 4*sway + 3*drop + 7*hide - 3*film + 8*peek + 8*recoil + 7*clutch
    body_y = (423 + 3.7*nod - 5*jump + 15*hide - 7*freeze + lift + 56*crouch
              + 47*peek - 23*rise + 10*lean - 14*shrug - 6*recoil + 3*press)
    x = (body_x - 4 + 3*drop + 1.8*sway + 2*tremor + 7*joy + 8*shake_side
         - 7*rise + 10*second_look + 4*flinch + 6*selfie)
    y = (body_y - 66 + 4*nod - 6*turn - 6*jump + 10*hide + 5*film + 5*slam
         + 13*shrug + 9*second_look + 9*crouch + 7*text - 5*flinch)
    tilt = (3*nod+4*sway-6*glance-4*jump-12*joy+9*hide+6*film-8*drop
            + 17*second_look - 6*take + 8*duck + 8*rise - 7*lean - 12*recoil
            + 5*shake_side - 7*shrug + 10*slam + 7*tap - 10*selfie + 10*text + 5*clutch)
    # Keep the playing area to the right of Dad, including the swept hair.
    x = max(258 + max(0, -tilt)*.6, min(277, x))

    def hoodie():
        path('M -68 250 Q -70 155 -64 84 C -64 33 -49 19 -11 14 L 37 7 Q 83 20 93 71 L 110 250 Z', '#10acae', K, 4)
        path('M -62 82 Q -56 30 -32 33 L 17 44 Q -31 51 -49 146 L -63 189 Z', T)
        path('M -64 181 Q -31 191 39 100 L 65 248 L -65 248 Z','#087488')
        path('M -20 2 L -18 -34 L 29 -38 L 33 14 Q 9 51 -20 2 Z',S,K,3)
        path('M -36 -12 Q -75 -20 -66 14 Q -56 35 -17 40 L 2 27 Z',T,K,3)
        path('M -31 33 Q -1 31 34 -21 C 72 -35 91 7 72 25 Q 37 57 -31 33 Z',T,K,3)
        path('M -22 32 Q 20 40 63 2 Q 66 27 -22 32 Z','#078892')
        path('M 42 -16 Q 72 -21 75 6 Q 67 -10 42 -16 Z','#9cfff2')
        for i in (-1,1):
            u = -18 + 13*i
            v = u + 6*sway + 4*i
            e(u,43,4,4,K)
            line([u,43,u+2*sway,62,v,87+6*i],K,6)
            line([u,43,u+2*sway,62,v,87+6*i],W,3)
            e(v,87+6*i,2.5,4,Y,K,1)


    def face_details():
        # The gaze follows the action unless the expression specifies a pose.
        look = min(1, turn*1.7) - freeze - second_look - selfie - .55*shake_side
        down = -3*look - 2*drop + 9*film + 10*(tap+text) + 3*clutch
        eye = (18+3*drop)*(1-blink)*turn
        pupil = 6.6-2.1*drop-3*freeze
        brow_y = -16 - 8*turn - 4*drop
        arch, slant, asymmetry = 7, 2, 3*turn
        closed_curve = 5-12*joy
        smile = 9 - 14*turn + 11*(film+selfie) - 6*joy + 5*freeze
        width = 14 - 4*turn + 8*joy
        cy = 35 + 5*turn - 3*joy
        laugh, gasp = joy, drop
        if expression is not None:
            # Height, pupil radius, brow height, arch, slant, asymmetry, lip curve.
            eye,pupil,brow_y,arch,slant,asymmetry,smile = {
                "bliss":    (0, 0,-16, 8, 1, 0, 12),
                "stern":    (9, 5,-12, 1, 1, 0, -5),
                "curious":  (16,7,-20, 6, 1,-7, -2),
                "startled": (21,4,-28, 8, 2, 3, -5),
                "laughing": (0, 0,-16, 7, 2, 0,  3),
                "nervous":  (15,5,-21, 3, 6, 1, -8),
                "smug":     (9, 6,-16, 4,-3, 5, 10),
                "angry":    (12,5,-12, 3,-8, 0, -9),
                "sleepy":   (5, 4,-12, 2, 3, 1,  0),
                "deadpan":  (16,3,-18, 0, 0, 0,  0),
            }[expression]
            laugh, gasp = float(expression=="laughing"), float(expression=="startled")
            look = 0 if expression in ("deadpan", "bliss", "sleepy") else .85
            down = -2*look
            width = 13 + 9*laugh - 3*gasp
            cy = 36 - 4*laugh + 4*gasp
            closed_curve = 5-12*laugh
        for i in (-1,1):
            u = -19 + i*22 - 4*look
            v = 5 - 2*look
            h = eye
            if expression == "smug" and i == 1:
                h = 0
            if h>3:
                e(u,v,16+2*i,h,'#fffdf1',K,2.5)
                px = u-(6+2*i)*look
                py = v+max(-.55*h,min(.55*h,down))
                e(px,py,pupil,min(h-abs(py-v)-1,pupil*1.42),K)
                e(px+1,py-2,1.6,1.8,'white')
            else:
                path(f'M {u-11} {v} Q {u} {v+2*closed_curve} {u+11} {v}',None,K,4)
            brow = brow_y + i*asymmetry
            path(f'M {u-11} {brow+slant*i} Q {u} {brow-arch} {u+11} {brow-slant*i}',None,K,4.5)
            e(u+5*i,25,8,3.4,'#ef8154')
        path('M -28 15 Q -38 23 -24 23', None,H,2.3)
        if expression=="nervous":
            path('M 19 10 Q 7 27 19 27 Q 29 27 19 10 Z','#85e3fa',K,1.6)
        if expression in ("sleepy", "curious"):
            e(-23,39,5,6 if expression=="curious" else 9,K)
            return
        # Interpolate both lips so shock can dissolve directly into laughter.
        top = cy+smile-17*gasp
        base = cy+smile+22*gasp+laugh*(18+4*sin(2*beat))
        a,b = -22-width,-22+width
        corner = cy-9 if expression=="smug" else cy
        path(f'M {a} {cy} C {a} {top} {b} {top} {b} {corner} C {b} {base} {a} {base} {a} {cy} Z',K,K,3)
        if laugh>0.18:
            e(-22,cy+0.75*smile+3,14*laugh,2.3*laugh,W)
        if laugh+gasp>0.22:
            e(-22,cy+0.75*(base-cy)-3,7*(laugh+gasp),2.7*(laugh+gasp),P)

    def head():
        # Far cup, face, and swept curls.
        e(-62,7,16,31,O,K,4)
        e(-64,7,9,23,Y,H,2)
        path('M -64 -28 Q -63 -70 5 -62 Q 72 -57 52 20 Q 44 68 -12 69 C -40 70 -68 55 -68 24 Z', L,K,4)
        path('M -63 40 Q -36 72 8 50 Q 33 39 28 -19 L 51 -21 Q 63 61 -12 67 Q -52 66 -63 40 Z',S)
        path('M -64 11 C -84 -8 -71 -29 -66 -41 Q -78 -45 -78 -61 Q -63 -55 -47 -69 Q -59 -73 -53 -91 Q -41 -79 -22 -88 C 15 -104 41 -89 57 -65 Q 83 -60 64 11 L 39 33 Q 23 11 21 -22 Q 1 -33 -29 -26 L -17 -38 Q -47 -43 -64 -24 Z',K,K,3)
        path('M -71 -57 Q -56 -55 -36 -74 Q -46 -75 -48 -83 Q -35 -74 -16 -82 C 17 -96 39 -78 46 -61 Q 5 -78 -19 -56 Q -11 -68 -15 -69 Q -48 -45 -71 -57 Z','#393562')
        path('M -58 -46 Q -20 -54 -2 -69 Q -4 -53 -58 -46 Z','#52487b')
        path('M -37 -77 Q -5 -96 13 -86 Q -1 -88 -37 -77 Z','#9772a5')
        face_details()
        # Padded headband with a small lightning mark on the ear cup.
        path('M -35 -84 C 13 -131 78 -83 64 -1 L 48 -7 Q 51 -100 -29 -80 Z',O,K,4)
        path('M -27 -86 C 0 -109 50 -100 60 -43 C 37 -95 10 -95 -27 -86 Z',Y)
        e(50,6,29,37,K)
        e(55,5,25,34,O,K,3)
        e(57,4,19,27,Y)
        e(58,6,17,24,'#ec5934')
        e(59,5,15,22,O,K,2)
        poly([60,-10,49,7,57,7,54,19,68,2,60,2,65,-10],W)

    layer(hoodie,body_x,body_y,size=520)
    layer(head,x,y,angle=tilt,scale=1+.075*lean-.045*recoil,size=248)

    phone_x = (224+4*sway+46*hide-12*film+9*joy+24*recoil+18*duck+11*peek
               +8*second_look+10*tap+32*text+2*typing+43*clutch)
    phone_y = (547+3*nod+174*hide-104*film+2*film*sin(6*ftime)+23*drop-19*freeze
               +68*crouch+34*peek-16*rise+lift-31*shrug-17*recoil+13*lean
               -43*tap+7*press-119*selfie-28*text+typing-51*clutch)
    angle = (12+3*sway-9*drop-14*hide-14*film+6*joy+9*shrug+12*recoil
             -6*slam+3*press+9*selfie-11*text-25*clutch)
    radians = angle*pi/180
    wx = phone_x + 57*cos(radians)+72*sin(radians)
    wy = phone_y - 57*sin(radians)+72*cos(radians)
    # Keep the sleeve connected to the rotated cuff as the phone moves.
    shoulder = body_y+55
    elbow = 581 + .65*(body_y-423) - 32*selfie - 13*film
    inner = min(wy, shoulder+95)
    path(f'M 341 {shoulder} Q 380 {shoulder+12} 374 {elbow} Q 362 {elbow+66} {wx+21} {wy+25} L {wx-15} {wy+12} L {wx+20} {wy-20} Q 309 {inner} 312 {shoulder+39}','#0b8f9f',K,4)
    path(f'M 352 {shoulder+11} Q 383 {elbow-19} 350 {elbow+19} Q 362 {elbow-51} 335 {shoulder+18} Z', T)

    def phone():
        path('M 3 41 Q 30 19 48 48 L 65 80 L 26 97 Q -8 85 -9 52 Z',L,K,3)
        box([-28,-55,26,49],'#6751be',K,4,10)
        box([-22,-50,22,44],'#a086f3',K,2,7)
        box([-19,-46,3,-12],'#584d85',K,2,6)
        for py in (-37,-21):
            e(-8,py,6,6,K)
            e(-10,py-2,2,2,W)
        e(11,-36,3,3,Y)
        if film:
            e(11,-36,7*film,7*film,'#ff1642',W,1.5)
            e(10,-37,(2+sin(beat))*film,(2+sin(beat))*film,'white')
        e(3,15,11,11,W,K,2)
        poly([0,9,0,21,9,15],P)
        tip = 8-18*press-6*typing
        side = 16-9*press+6*typing
        path(f'M 47 65 Q 10 61 11 38 Q {side-11} {tip+1} {side} {tip} Q {side+8} {tip-2} 27 24 Q 47 26 50 49',L,K,3)
        for j in range(3):
            box([-34+j,8+12*j,-13+j,22+12*j],L,K,2,6)
        path('M 27 70 L 68 49 Q 82 53 87 69 L 48 94 Q 28 94 27 70 Z',T,K,3)
        for j in range(5):
            line([35+j*7,69-j*3,45+j*7,84-j*3],'#077889',2)
    layer(phone,phone_x,phone_y,angle=angle,size=202)
