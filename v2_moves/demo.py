"""Offline V2 renderer. Pass --mood to use a single history-based story."""
import argparse
import json
import math
from functools import lru_cache, partial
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
from openings import camera_crop, illumination, movement_focus, opening_for
from stories import DURATION, plan_next
from story_history import story_record

BASE = Path(__file__).resolve().parent
FPS = 30
SECONDS = DURATION


@lru_cache(maxsize=256)
def _caption_layout(text, quality):
    """Reserve 24 units per side on the 360-wide canvas, including the outline."""
    def half_width(row, size):
        font = a.face(size * quality)
        left, _, right, _ = font.getbbox(row, anchor='mm', stroke_width=3 * quality)
        return max(-left, right) / quality

    for size in range(36, 27, -1):
        if half_width(text, size) <= 156:
            return size, (text,)

    # Use the left edge for the speaker badge so a second row stays above faces.
    # Prefer the most balanced word break. A long unbroken token may need splitting.
    choices = []
    for i, char in enumerate(text):
        if char.isspace():
            rows = text[:i].rstrip(), text[i:].lstrip()
            if all(rows):
                widest = max(half_width(row, 25) for row in rows)
                if widest <= 125:
                    choices.append((widest, rows))
    if choices:
        return 25, min(choices)[1]
    middle = len(text) // 2
    return 25, (text[:middle], text[middle:])


def caption(t, lines):
    for start, stop, who, text in lines:
        if start <= t < stop:
            size, rows = _caption_layout(text, a.z)
            size *= .96 + .04 * smooth(0, .12, t - start)
            color = Y if who == 'DAD' else T
            if len(rows) == 1:
                bx, by, x, y = 180, 69, 180, 102
            else:
                bx, by, x, y = 51, 91, 211, 74
            a.box([bx-27, by-11, bx+27, by+11], K, K, 1, 5)
            a.words(bx, by, who, 16, color)
            for row in rows:
                a.words(x, y+2, row, size, K, K, 3)
                a.words(x, y, row, size, W, K, 2.7)
                y += 34
            break


def scene_at(index, first_video=0, story=None):
    """Resolve all actor, setting and lighting controls without drawing."""
    if type(index) is not int or index < 0:
        raise ValueError('Expected a non-negative frame index')
    which, local = divmod(index, (story.duration if story else SECONDS)*FPS)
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
    father = episode.father.sample(t, centered=story is not None)
    child = episode.son.sample(t, centered=story is not None)
    # Bring the lights up on the reveal, keeping the legacy demo unchanged.
    light_time = t + .21 if story is not None else t + .05
    power = max((smooth(start, start+.26, light_time) * (1-smooth(end-.18, end, t))
                 for start, end in episode.lights), default=0.0)
    power = illumination(opening.lighting, t, power)
    return t, opening, father, child, expressions, power, episode.lines


def _return_pose(current, opening, weight):
    """Blend toward the initial cue, including when the last gesture repeats it."""
    pose = {name: (amount * (1 - weight), age) for name, (amount, age) in current.items()}
    first = next(iter(opening))
    retained, age = pose.get(first, (0, 0))
    pose[first] = (retained + weight, age * (1 - weight))
    return pose


def playback_scene_at(index, first_video=0, story=None):
    """Ease single stories toward frame zero without replaying the opening caption."""
    t, opening, father, child, expressions, power, lines = scene_at(index, first_video, story)
    # The first frame of the next play completes the return. Keep the last frame moving.
    weight = smooth(story.duration - .5, story.duration, t) if story is not None else 0.0
    if weight:
        _, _, dad_start, son_start, faces_start, light_start, _ = scene_at(0, first_video, story)
        father = _return_pose(father, dad_start, weight)
        child = _return_pose(child, son_start, weight)
        if weight >= .5:
            expressions = faces_start
        power = a.mix(power, light_start, weight)
    return t, opening, father, child, expressions, power, lines, weight


def _room_time(t, story):
    """Wrap party beams through zero on replay by shifting clocks in the unlit gap."""
    if story is not None and len(story.episode.lights) > 1:
        first, second = story.episode.lights[:2]
        if first[0] == 0 and t >= (first[1] + second[0]) / 2:
            return t - story.duration
    return t


def frame(index, quality=4, first_video=0, story=None):
    t, opening, father, child, expressions, power, lines, loop_weight = playback_scene_at(
        index, first_video, story
    )
    a.init(quality)
    room(_room_time(t, story), power, opening.location, opening.palette)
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
    focus, focus_y = movement_focus(tap, father.get('freeze', (0,))[0])
    w,h = a.im.size
    crop = camera_crop(opening.shot, t, w, h, focus, power, focus_y, loop_weight)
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


def encoder_args(output, episodes, *, silent, seconds=SECONDS):
    audio = (['-f', 'lavfi', '-i', f'anullsrc=r=44100:cl=stereo:d={episodes * seconds}']
             if silent else ['-stream_loop', str(episodes-1), '-i', str(BASE/'beat.wav')])
    return ['ffmpeg','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24',
            '-s','1080x1920','-r',str(FPS),'-i','-', *audio,
            '-c:v','libx264','-threads','3','-preset','veryfast',
            '-crf','16','-pix_fmt','yuv420p','-c:a','aac','-b:a','160k',
            '-movflags','+faststart',str(output)]


def encode(output, story, first_video, *, silent):
    episodes = 1 if story else len(EPISODES)
    seconds = story.duration if story else SECONDS
    args = encoder_args(output, episodes, silent=silent, seconds=seconds)
    count = episodes*seconds*FPS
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

