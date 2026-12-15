"""Offline V2 renderer. Pass --mood to use a single history-based story."""
import argparse
import json
import math
from functools import partial
from multiprocessing import Pool
from pathlib import Path
import subprocess
import sys
import time

from PIL import Image, ImageDraw
import art2 as a
from art2 import K, W, Y, T, P, smooth
from episodes import EPISODES
from dad2 import dad
from son2 import son
from room2 import room
from openings import camera_crop, illumination, opening_for
from stories import DURATION, plan_next
from story_history import story_record

BASE = Path(__file__).resolve().parent
FPS = 30
SECONDS = DURATION


def caption(t, lines):
    for start, stop, who, text in lines:
        if start <= t < stop:
            age = t - start
            scale = .87 + .13 * smooth(0, .12, age) + .04 * math.exp(-6*age)*math.sin(23*age)
            color = Y if who == 'DAD' else T
            n = 36
            while a.face(n*a.z).getlength(text) > 310*a.z and n > 12:
                n -= 1
            size = n*scale
            a.box([158,61,202,80], K, K, 1, 5)
            a.words(180,69,who,13,color)
            a.words(180,105,text,size,K,K,3)
            a.words(180,102,text,size,W,K,2.7)
            break


def scene_at(index, first_video=0, story=None):
    """Resolve all actor, setting and lighting controls without drawing."""
    if type(index) is not int or index < 0:
        raise ValueError('Expected a non-negative frame index')
    which, local = divmod(index, SECONDS*FPS)
    t = local / FPS
    if story is None:
        if which >= len(EPISODES):
            raise ValueError('Frame outside episode sequence')
        episode = EPISODES[which]
        opening = opening_for(first_video + which)
        expressions = episode.father_expression, episode.son_expression
    else:
        if which != 0:
            raise ValueError('Frame outside story')
        episode, opening = story.episode, story.opening
        expressions = story.expressions_at(t)
    father = episode.father.sample(t)
    child = episode.son.sample(t)
    power = max((smooth(start-.05, start+.21, t) * (1-smooth(end-.18, end, t))
                 for start, end in episode.lights), default=0.0)
    power = illumination(opening.lighting, t, power)
    return t, opening, father, child, expressions, power, episode.lines


def frame(index, quality=4, first_video=0, story=None):
    t, opening, father, child, expressions, power, lines = scene_at(index, first_video, story)
    a.init(quality)
    room(t, power, opening.location, opening.palette)
    dad(t, father, expressions[0])
    son(t, child, expressions[1])
    # Small accents draw the eye to the movement that motivates the cut.
    tap = father.get('tap',(0,))[0]
    if tap > 0:
        radius = tap * (1-math.cos(t*4*math.pi)) / 2
        for j in range(3):
            x, y = 147 + j*4, 416+j*10
            a.line([x,y,x+12*radius,y+(j-1)*7*radius], K, 5)
            a.line([x,y,x+12*radius,y+(j-1)*7*radius], Y, 2.5)
    recording = child.get('film',(0,))[0]
    if recording > .55:
        a.box([234,177,308,202],K,None,1,7)
        a.e(247,189,5,5,P if t%1 < .65 else '#a92656')
        a.words(278,188,'REC',16,W)
    # Ease in on the tap or the startled pause. Keep the captions screen-fixed.
    focus = max(tap, father.get('freeze',(0,))[0])
    w,h = a.im.size
    crop = camera_crop(opening.shot, t, w, h, focus, power, .67 if tap else .36)
    if crop != (0, 0, w, h):
        a.im = a.im.resize((w,h),Image.Resampling.BICUBIC,box=crop)
        a.d = ImageDraw.Draw(a.im)
    caption(t,lines)
    return a.im


def render_frame(index, first_video=0, story=None):
    return frame(index, first_video=first_video, story=story).resize(
        (1080,1920), Image.Resampling.LANCZOS).tobytes()


def read_reels(history_path=BASE.parent / 'assets' / 'music_history.json'):
    if not history_path.exists():
        return []
    history = json.loads(history_path.read_text(encoding='utf-8'))
    if not isinstance(history, dict) or not isinstance(history.get('reels'), list):
        raise ValueError('Expected a reels list in music history')
    return history['reels']


def next_video_number(history_path=BASE.parent / 'assets' / 'music_history.json'):
    return len(read_reels(history_path))


def encoder_args(output, episodes, *, silent):
    audio = (['-f', 'lavfi', '-i', f'anullsrc=r=44100:cl=stereo:d={episodes * SECONDS}']
             if silent else ['-stream_loop', str(episodes-1), '-i', str(BASE/'beat.wav')])
    return ['ffmpeg','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24',
            '-s','1080x1920','-r',str(FPS),'-i','-', *audio,
            '-c:v','libx264','-threads','3','-preset','veryfast',
            '-crf','16','-pix_fmt','yuv420p','-c:a','aac','-b:a','160k',
            '-movflags','+faststart',str(output)]


def encode(output, story, first_video, *, silent):
    episodes = 1 if story else len(EPISODES)
    args = encoder_args(output, episodes, silent=silent)
    count = episodes*SECONDS*FPS
    start = time.monotonic()
    draw = partial(render_frame, first_video=first_video, story=story)
    with Pool(4) as workers, subprocess.Popen(args,stdin=subprocess.PIPE) as encoder:
        for i, pixels in enumerate(workers.imap(draw,range(count))):
            encoder.stdin.write(pixels)
            if (i+1)%60 == 0:
                print(f'{i+1}/{count} frames',flush=True,file=sys.stderr)
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError('FFmpeg failed to encode demo')
    print(f'{output} rendered in {time.monotonic()-start:.1f}s',file=sys.stderr)


def render(mood=None):
    reels = read_reels()
    story = plan_next(mood, reels) if mood is not None else None
    output = BASE / ('V2-story.mp4' if story else 'V2-movements.mp4')
    encode(output, story, len(reels), silent=False)
    # Only the publisher may save this metadata after it receives a media ID.
    return {'v2_story': story_record(story)} if story else {}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mood', help='Story mood. Unrecognized values use the neutral catalog.')
    render(parser.parse_args().mood)

