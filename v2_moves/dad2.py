"""Blend reusable character poses at 120 bpm."""
from math import cos, sin, pi
from art2 import *

_navy = '#393758'
_honey = '#f79729'
_skin = '#f9aa68'
_shade = '#d96c42'


def _boot():
    path('M -12 -7 Q -2 -3 8 -8 Q 13 -4 19 -3 Q 27 -2 25 10 Q 23 15 9 15 L -12 15 Q -17 14 -15 3 Z', W, K, 3)
    path('M -13 -3 L -5 0 Q 0 4 0 9 L -14 9 Z', O)
    line([-14, 9, 24, 9], K, 2)
    line([5, -2, 3, 2], K, 2)
    line([10, -3, 8, 2], K, 2)


def _torso():
    path('M -24 -8 Q -7 -16 21 -10 Q 37 -4 37 19 Q 40 29 43 51 Q 46 67 33 69 Q 6 75 -32 68 Q -42 66 -40 54 L -35 12 Q -35 -3 -24 -8 Z', Y, K, 3)
    path('M -33 7 Q -26 12 -25 28 Q -23 65 41 55 Q 42 65 32 67 Q 0 73 -31 66 Q -41 65 -38 54 Z', _honey)
    path('M -10 -7 Q 4 3 7 17 Q 17 2 20 -6 Z', _shade, K)
    path('M -21 -6 L -13 -12 L 7 12 L -7 18 Z', W, K)
    path('M 8 12 L 16 -11 L 24 -6 L 20 15 Z', W, K)
    path('M 8 13 Q 12 34 11 66', None, H, 1.5)
    for y in (25, 40, 55):
        e(8, y, 1.8, 1.8, K)
    path('M 17 23 L 34 21 L 34 34 L 26 39 L 18 35 Z', _honey, H, 1.5)
    line([18, 26, 33, 24], W, 2)
    line([30, 18, 30, 24], K, 3)


# Facial controls: brow tension, smile, raised brow, open mouth, wink, surprise.
_FACES = {
    "neutral":   (0, 0, 0, 0, 0, 0),
    "stern":     (1, 0, 0, 0, 0, 0),
    "happy":     (0, 1, 0, 0, 0, 0),
    "wink":      (0, 1, 1, 0, 1, 0),
    "shocked":   (0, 0, 0, 1, 0, 1),
    "sleepy":    (0, 0, 0, .45, 0, 0),
    "skeptical": (.35, 0, 1, 0, 0, 0),
    "worried":   (-1, 0, 0, 0, 0, .25),
    "smug":      (.2, 0, .65, 0, 0, 0),
    "excited":   (0, 1, 0, .45, 0, 0),
}
EXPRESSIONS = frozenset(_FACES)


def _head(stern, joy, ask, blink, talk, wink, freeze, expression):
    if expression is not None:
        stern, joy, ask, talk, wink, freeze = _FACES[expression]
        blink = False
    # Near ear and cheek, greying temples and the trilby.
    e(-42, 4, 11, 14, _skin, K, 3)
    path('M -48 2 Q -46 -4 -40 3 L -44 8', None, H, 2)
    path('M -42 -23 Q -38 -48 1 -45 Q 41 -42 42 -21 L 42 3 Q 51 29 31 39 Q 20 47 -4 44 Q -39 44 -40 16 Z', _skin, K, 3)
    path('M -38 13 Q -30 46 35 33 Q 26 45 -6 42 Q -34 41 -38 13 Z', _shade)
    path('M -45 -31 L -28 -31 Q -34 -17 -35 -1 L -40 4 Q -47 -9 -45 -31 Z', K)
    path('M -43 -14 L -37 -8 L -38 0 L -42 -4 Z', '#9486aa')
    path('M -40 -32 L -34 -60 Q -30 -73 -15 -67 Q -3 -63 13 -68 Q 28 -72 32 -58 L 37 -32 Z', _navy, K, 3)
    path('M -31 -56 Q -22 -62 -13 -58 Q -6 -55 10 -61 Q 25 -67 28 -55 Q 11 -50 -31 -56 Z', K)
    path('M -38 -48 Q -3 -41 34 -48 L 36 -35 L -39 -35 Z', O, K)
    line([-32,-43,-18,-41],Y,2)
    path('M -57 -38 Q -47 -41 -33 -38 Q -5 -33 41 -39 Q 57 -39 53 -33 Q 49 -26 9 -26 Q -60 -25 -57 -38 Z', _navy, K, 3)
    path('M -52 -35 Q -21 -29 10 -32', None, '#776b99', 2)

    # Thick glasses. Pupils track the son until Dad gives in to the beat.
    line([-43,-10,-31,-7,39,-6], K, 5)
    for side in (-1, 1):
        cx = 6 + side * 20
        box([cx-19,-14,cx+19,12], '#fff3d8', K, 3.5, 9)
        if expression == "excited":
            e(cx, 0, 7, 9, K)
            poly([cx, -7, cx+2, -2, cx+6, 0, cx+2, 2, cx, 7,
                  cx-2, 2, cx-6, 0, cx-2, -2], Y)
        elif expression == "sleepy":
            path(f'M {cx-9} -1 Q {cx} 6 {cx+9} -1', None, K, 3)
        elif joy-wink > .45 or (wink > .45 and side == 1) or blink:
            path(f'M {cx-7} 2 Q {cx} {-9 if joy>.45 else 3} {cx+8} 2', None, K, 3)
        else:
            eye = cx + 5*(1-freeze)
            e(eye, 0, 4.7-2*freeze, 6.4-3*freeze, K)
            e(eye+1, -2, 1.5, 1.5, W)
            if expression == "smug" or (expression == "skeptical" and side < 0):
                box([cx-8,-8,cx+12,0], '#fff3d8')
                line([cx-8,0,cx+12,0], K, 2)
        tilt = (4.5 * stern - 2 * ask) * side
        lift = -19 - 3 * ask * side - 2 * joy
        path(f'M {cx-13} {lift+tilt} Q {cx-3} {lift-4} {cx+13} {lift-tilt}', None, K, 4)
        line([cx-13,-4,cx-9,-8], '#ebceab', 2)
    e(-25, 17, 7, 3, '#f08655')
    e(37, 16, 5, 3, '#f08655')
    # Mouth opens on syllables. The moustache splits above the smile.
    opening = 1 + 7*joy + talk*5 + 3*ask
    if expression == "worried":
        path("M -1 33 Q 8 24 19 33", None, K, 3)
    elif expression == "smug":
        path("M 4 29 Q 18 34 24 25", None, K, 3)
    elif expression == "skeptical":
        line([8,31,21,28], K, 3)
    else:
        e(9, 29, 7+6*joy-3*freeze, opening, K)
    if opening > 4:
        e(9, 29+opening*.5, 4+joy, opening*.36, P)
    if joy > .6:
        line([1,26,17,26],W,3)
    path('M 9 15 C -4 5 -10 25 -23 18 Q -20 34 9 23 Q 35 34 41 18 C 28 25 22 7 9 15 Z', K)
    path('M 2 9 Q 9 3 16 8 Q 23 16 11 17 Q 1 18 2 9 Z', '#f98b50', K, 2)
    e(10, 9, 3, 1.5, '#ffd499')


def _hand(point, thumb, palm):
    if palm > .03:
        for i in (-1, 0, 1):
            joint([4*i, -3, (4+3*palm)*i, -5-(15-3*abs(i))*palm], _skin, 5)
    if thumb > .03:
        joint([5, -1, 7, -5-16*thumb], _skin, 8)
    if point > .03:
        joint([-4, -1, -4, -4-19*point], _skin, 6)
    e(0, 0, 10, 11, _skin, K, 2.5)
    if thumb < .5:
        e(5, -4, 6, 5, _skin, K, 2)
    line([-5, 2, 2, 2], H, 1.5)
    line([-4, 6, 1, 6], H, 1.5)


MOVES = frozenset((
    "idle", "scold", "tap", "disco", "robot", "freeze", "wink",
    "clap", "wave", "shrug", "arms_crossed", "think", "facepalm",
    "salute", "listen", "nod", "shake_head", "bhangra", "shuffle", "squat", "kick",
))


def dad(t, moves, expression=None):
    """Draw one pose. Global time keeps dancing feet aligned across edits."""
    if expression is not None and (not isinstance(expression, str) or expression not in EXPRESSIONS):
        raise ValueError(f"Unknown Dad expression: {expression!r}")
    # Unallocated weight is the rest pose. Normalize overlapping full poses.
    total = max(1., sum(weight for name, (weight, _) in moves.items() if name in MOVES))
    def weight(name):
        return moves.get(name, (0, 0))[0] / total

    scold, tap, disco, robot, freeze, wink = (
        weight(name)
        for name in ("scold", "tap", "disco", "robot", "freeze", "wink")
    )
    clap, wave, shrug, crossed, think, facepalm, salute, listen = map(
        weight, ("clap", "wave", "shrug", "arms_crossed", "think", "facepalm", "salute", "listen"))
    nod, shake, bhangra, shuffle, squat, kick = map(
        weight, ("nod", "shake_head", "bhangra", "shuffle", "squat", "kick"))
    phase = 2*pi*t
    hit = cos(phase)
    tick = 2*smooth(-.46, .46, hit)-1
    toe = .5-.5*cos(2*phase)
    wag = sin(4*pi*moves.get("scold", (0,0))[1])
    pulse = sin(2*phase)
    sink = squat*(.5-.5*hit)
    stomp = bhangra*(.5+.5*cos(2*phase))
    stride = shuffle*sin(phase)
    rock = sin(phase)*shake
    stern = scold + tap + .5*robot + crossed + shake + .6*think
    joy = disco + wink + bhangra + .7*clap + wave + kick
    talk = scold*(.5+.5*wag) + freeze
    blink = (.81 < t % 2.4 < .895) and freeze+wink+robot < .1
    sway = disco*hit
    bounce = disco*cos(phase*2)
    x = 96 + 12*sway + 4*scold - 6*tap + 5*robot*tick + 6*wink
    x += 11*stride + 7*hit*(bhangra+kick) + 5*listen
    y = (294 + 1.5*sin(t*pi)*(1-freeze) - 7*bounce + 4*stern
         + tap*4*toe + robot*8*toe - 8*freeze)
    y += 26*sink + 8*shuffle*toe - 7*stomp + 5*nod*pulse + 6*facepalm
    e(99, 453, 70-18*freeze, 8, '#77353f')
    e(99, 452, 53-12*freeze, 5, '#542741')
    for side in (-1,1):
        lift = disco*max(0,-side*hit)**1.5 + freeze*(.85+.33*side)
        accent = max(0,-side*hit)
        strike = kick*accent**2
        slide = shuffle*max(0,side*hit)
        lift += bhangra*accent*.75
        step = tap*toe if side == 1 else 0
        shoe_x = 96 + side*(26 + 10*lift + 8*robot)
        shoe_y = 444 - 48*lift - 9*step
        knee_x = 96 + side*(26+24*lift+18*robot+6*step) + 8*sway + 7*tick*robot
        knee_y = 402 - 43*lift - 7*step
        shoe_x += side*(23*strike + 12*squat + 9*bhangra) + 16*stride
        shoe_y -= 58*strike + 15*slide
        knee_x += side*(15*strike + 26*sink + 7*bhangra) + 17*stride
        knee_y += 12*sink - 36*strike - 8*slide
        joint([x+side*16,y+58,knee_x,knee_y,shoe_x,shoe_y], _navy, 20)
        line([knee_x-5,knee_y,shoe_x-5,shoe_y-9], '#625780', 3)
        layer(_boot, shoe_x, shoe_y, angle=side*(19*lift+34*strike+14*slide)+26*step, size=66)
    box([x-31,y+48,x+34,y+77], _navy, K, 3, 12)
    hands = []
    for side in (-1,1):
        shoulder = x+side*29
        drive = smooth(-.7,.68,-side*hit)
        cue = scold if side == 1 else 0
        thumb = wink if side == 1 else 0
        # Offsets from the neutral elbow and wrist. Robot forearms pivot
        # between upright and dropped, pausing at both ends of each beat.
        elbow_x = x+side*49 + side*(robot*16 + freeze*13)
        elbow_x += disco*(96+side*(57+10*drive) - (x+side*49))
        elbow_y = y+25 - disco*(4+45*drive) - 22*robot - 31*freeze
        wrist_x = x+side*36 + side*(29*robot + 28*freeze)
        wrist_x -= side*robot*43*(1-tick*tick)**.5
        wrist_x += disco*(96+side*(32+37*drive) - (x+side*36))
        wrist_x += cue*(50+5*wag-36) + thumb*21
        wrist_y = y+53 - disco*(5+113*drive) - (50+43*side*tick)*robot
        wrist_y -= (60-5*wag)*cue + 49*thumb + 102*freeze
        # Targets are local to the shirt, measured from the neutral arm.
        # Each row is (blend, elbow x/y, wrist x/y, palm rotation).
        poses = [
            (clap, side*45, 34, side*(9+28*toe), 18+6*toe, -side*15),
            (shrug, side*52, 20-6*toe, side*64, -7-7*toe, -side*55),
            (crossed, side*40, 37, -side*24, 18+side*6, -side*75),
            (bhangra, side*51, -13-10*stomp, side*(61+4*pulse), -54-12*stomp, side*14*pulse),
            (shuffle, side*45, 26, side*21, 25+24*hit*side, side*28),
            (squat, side*48, 28, side*48, 72-12*sink, -side*90),
            (kick, side*50, 16+13*side*hit, side*59, 5+38*side*hit, side*20),
        ]
        if side == 1:
            poses += [
                (wave, 54, 9, 61+6*pulse, -34, -32*pulse),
                (think, 35, 25, 16, -4+2*pulse, -28),
                (salute, 64, -21, 47, -68, 72),
            ]
        else:
            poses += [
                (facepalm, -44, 2, -10, -50, -14),
                (listen, -50, 2, -46, -35, 20),
            ]
        angle = -side*14*(cue+drive*disco)-(24+14*wag)*cue + 90*robot*side
        for amount, ex, ey, wx, wy, rotation in poses:
            elbow_x += amount*(ex-side*49)
            elbow_y += amount*(ey-25)
            wrist_x += amount*(wx-side*36)
            wrist_y += amount*(wy-53)
            angle += amount*rotation
        joint([shoulder,y+6,elbow_x,elbow_y,wrist_x,wrist_y], _skin, 13)
        joint([shoulder,y+6,mix(shoulder,elbow_x,.62),mix(y+6,elbow_y,.62)], _honey, 22)
        point = cue + drive*disco + bhangra
        palm = clap + shrug + (wave+salute if side == 1 else facepalm+listen)
        front = crossed + clap + shuffle + (think if side == 1 else facepalm)
        hands.append((elbow_x,elbow_y,wrist_x,wrist_y,point,angle,thumb,palm,front))
    layer(_torso, x, y, angle=-5*sway+6*freeze-7*listen+5*stride, size=168)
    head_x = x+3 + 6*disco*sin(phase) + 5*wink + robot*8*tick
    tilt = 8*sway - 5*stern - 11*wink + 8*freeze + tap*6*toe
    head_x += 10*rock + 8*listen - 4*facepalm
    tilt += 7*rock - 12*listen + 11*facepalm + 9*think + 5*nod*pulse + 6*bhangra*hit
    layer(lambda: _head(stern,joy,wink+shrug+listen,blink,talk,wink,freeze,expression),
          head_x,y-46-3*bounce+6*nod*pulse+5*facepalm,angle=tilt,size=180)
    for ex,ey,wx,wy,point,angle,thumb,palm,front in hands:
        if front > .02:
            # Reveal the forearm from the wrist as it swings in front of Dad.
            reach = smooth(0, .65, front)
            joint([mix(wx,ex,reach),mix(wy,ey,reach),wx,wy], _skin, 13)
        layer(lambda: _hand(point,thumb,palm), wx,wy,angle=angle,size=70)
