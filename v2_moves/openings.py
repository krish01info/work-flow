"""Repeatable styling based on the ordinal of the published Reel."""
from dataclasses import dataclass
from functools import lru_cache
from math import cos, pi

from art2 import smooth

LOCATIONS = ('bedroom', 'rooftop', 'studio', 'classroom', 'stage', 'cafe', 'gym', 'arcade')
LIGHTING = ('soft', 'pulse', 'spotlight')
# Distinct midtone targets. Alternate cool and warm colors, including at wraparound.
PALETTES = {
    'lagoon': (22, 184, 196), 'tangerine': (255, 125, 42),
    'violet': (137, 80, 245), 'lemon': (250, 212, 64),
    'marine': (40, 116, 244), 'rose': (237, 67, 124),
    'mint': (54, 219, 146), 'plum': (182, 61, 178),
    'ice': (111, 211, 254), 'coral': (253, 97, 85),
    'jade': (25, 145, 114), 'peach': (255, 176, 117),
}
# Zoom, horizontal and vertical crop anchors, all normalized to the canvas.
SHOTS = {
    'wide': (1.0, .5, .5),
    'dad': (1.62, .22, .36),
    'duo': (1.15, .5, .47),
    'son': (1.62, .82, .57),
    'phone': (1.73, .74, .86),
}


@dataclass(frozen=True)
class Opening:
    location: str
    palette: str
    shot: str
    lighting: str


def opening_for(number):
    if type(number) is not int or number < 0:
        raise ValueError("Video number must be a non-negative integer")
    # Offset each new pass through the locations so each gets different colors.
    cycle, slot = divmod(number, len(LOCATIONS))
    return Opening(LOCATIONS[(slot + 3*cycle) % len(LOCATIONS)],
                   tuple(PALETTES)[number % len(PALETTES)],
                   tuple(SHOTS)[number % len(SHOTS)],
                   LIGHTING[number % len(LIGHTING)])


def select_opening(number, recent, story_id):
    """Adapt the numbered opening to actual posts, oldest first in recent."""
    baseline = opening_for(number)
    if not isinstance(recent, (list, tuple)) or not recent:
        return baseline
    records = [r for r in reversed(recent) if isinstance(r, dict)]
    match_story = isinstance(story_id, str) and bool(story_id.strip())

    def choose(field, choices, window):
        choices = tuple(choices)
        start = choices.index(getattr(baseline, field))
        ordered = choices[start:] + choices[:start]
        # Missing fields on older posts should not erase the last known value.
        used = []
        previous_story = None
        for record in records:
            value = record.get(field)
            if not isinstance(value, str) or value not in choices:
                continue
            if len(used) < window:
                used.append(value)
            if previous_story is None and match_story and record.get('story_id') == story_id:
                previous_story = value
            if len(used) == window and (not match_story or previous_story is not None):
                break

        def penalty(value):
            # Prefer older values within the window. Beyond it, even when all
            # choices have been used, ties retain the rotated numbered order.
            age = used.index(value) if value in used else window
            return age == 0, value == previous_story, -age

        return min(ordered, key=penalty)

    return Opening(choose('location', LOCATIONS, 4),
                   choose('palette', PALETTES, 6),
                   choose('shot', SHOTS, 2),
                   choose('lighting', LIGHTING, 1))


@lru_cache(maxsize=len(PALETTES))
def tint_table(palette):
    # Retain ink outlines and bright highlights. Only color the scenery.
    return [round(v + .62 * (target-127.5) * min(v, 255-v)/127.5)
            for target in PALETTES[palette] for v in range(256)]


def illumination(style, t, power):
    if style == 'pulse':
        return power * (.78 + .22*cos(4*pi*t))
    if style == 'spotlight':
        return power * (.55 + .45*smooth(-1, 1, cos(2*pi*t)))
    if style == 'soft':
        return .78 * power
    raise ValueError(f"Unknown lighting: {style}")


def movement_focus(tap, freeze):
    """Hold zoom between focused poses and follow the foot as its cue fades in."""
    return tap + freeze, .36 + (.67 - .36) * tap


def camera_crop(shot, t, width, height, focus=0, power=0, focus_y=.5, loop_weight=0):
    zoom, x, y = SHOTS[shot]
    opening = max(1 - smooth(.36, 1.42, t), loop_weight)
    zoom = 1 + (zoom-1)*opening + .14*focus + .018*power*(1-cos(4*pi*t))
    dx, dy = width*(1-1/zoom), height*(1-1/zoom)
    left = dx * (opening*x + (1-opening)*.25)
    top = dy * (opening*y + (1-opening)*focus_y)
    return left, top, width-dx+left, height-dy+top

