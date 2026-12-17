"""Plan a short Reel without drawing, writing history or making requests."""
from bisect import bisect_right
from dataclasses import dataclass, replace
from math import isfinite

import dad2
import son2
from episodes import Episode
from moves import Track
from openings import Opening, opening_for, select_opening
from story_history import history_entries, story_record
from stories_energy import STORIES as ENERGY
from stories_feeling import STORIES as FEELING


CATALOG = {**ENERGY, **FEELING}
BEAT_TIMES = (0.0, 1.5, 3.0, 5.5)
DURATION = 8
# 30 s lets a Reel cover a whole short original-sound clip.
MAX_DURATION = 30
# Music-only reactions after the dialogue. Keep quieter stories gentle.
REACTIONS = {
    'party': (('disco', 'film'), ('shuffle', 'bounce'), ('bhangra', 'headbang'), ('wink', 'laugh')),
    'hype': (('kick', 'double_take'), ('shuffle', 'bounce'), ('robot', 'film'), ('clap', 'laugh')),
    'unknown': (('tap', 'glance'), ('nod', 'sway'), ('disco', 'film'), ('wink', 'laugh')),
    'love': (('listen', 'sway'), ('nod', 'glance'), ('wave', 'selfie'), ('wink', 'laugh')),
    'sad': (('listen', 'clutch'), ('nod', 'glance'), ('listen', 'lean_in'), ('nod', 'clutch')),
    'devotional': (('nod', 'sway'), ('listen', 'glance'), ('nod', 'lean_in'), ('listen', 'clutch')),
}
# The prompt and the punchline belong to the same premise. Never mix unrelated pairs.
LIGHTS = {
    'party': ((0, 1.46), (3, 8)),
    'hype': ((2.9, 7.92),),
    'unknown': ((3, 5.48),),
    'love': (), 'sad': (), 'devotional': (),
}


def normalize_mood(mood):
    key = mood.strip().lower() if isinstance(mood, str) else ''
    return key if key in CATALOG else 'unknown'


@dataclass(frozen=True)
class Story:
    story_id: str
    mood: str
    opening: Opening
    episode: Episode
    expressions: tuple
    duration: int = DURATION

    def expressions_at(self, t):
        if not isfinite(t) or not 0 <= t < self.duration:
            raise ValueError('Playhead outside the story')
        if t >= DURATION:
            # Let poses drive expressions once the spoken punchline is over.
            return None, None
        return self.expressions[bisect_right(BEAT_TIMES, t) - 1]


def extend_story(story, seconds):
    """Keep all four lines at their original pace and continue moving to the music."""
    if type(seconds) is not int or not DURATION <= seconds <= MAX_DURATION:
        raise ValueError(f'Expected a whole number of seconds from {DURATION} to {MAX_DURATION}')
    if seconds == story.duration:
        return story
    episode = story.episode
    reactions = REACTIONS[story.mood]
    # Rotate the starting move for different stories, consistently across retries.
    offset = sum(map(ord, story.story_id)) % len(reactions)
    last_pair = tuple(next(name for t, name in reversed(track.cues) if t < DURATION)
                      for track in (episode.father, episode.son))
    if reactions[offset] == last_pair:
        offset += 1
    cues = [(t, reactions[(offset + i) % len(reactions)])
            for i, t in enumerate(range(DURATION, seconds, 2))]

    def extend(track, library, actor):
        moves = [(t, name) for t, name in track.cues if t < DURATION]
        for t, pair in cues:
            if pair[actor] != moves[-1][1]:
                moves.append((t, pair[actor]))
        return Track(library, moves, fade=track.fade)

    lights = LIGHTS[story.mood]
    if lights and seconds > DURATION:
        lights = (*lights, (DURATION, seconds - .1))
    return replace(story, duration=seconds, episode=replace(
        episode, lights=lights,
        father=extend(episode.father, dad2.MOVES, 0),
        son=extend(episode.son, son2.MOVES, 1)))


def _track(library, beats, actor):
    # Holding a gesture across two lines should not reset its animation clock.
    cues = []
    for start, beat in zip(BEAT_TIMES, beats, strict=True):
        if not cues or beat[actor] != cues[-1][1]:
            cues.append((start, beat[actor]))
    return Track(library, cues)


def generate_story(mood, number, *, mood_index=None):
    """Use the overall post number for styling, and this mood's count for dialogue."""
    opening = opening_for(number)
    mood = normalize_mood(mood)
    index = number if mood_index is None else mood_index
    if type(index) is not int or index < 0:
        raise ValueError('Mood index must be a non-negative integer')
    premises = CATALOG[mood]
    turn, slot = divmod(index, len(premises))
    name, setups, endings = premises[slot]
    intro = turn % len(setups)
    # Alternate the setup first; shift the ending on the first return as well.
    ending = (turn // len(setups) + intro) % len(endings)
    beats = setups[intro] + endings[ending]
    identity = f'{mood}/{name}/{intro}-{ending}'
    return build_story(identity, mood, opening, beats)


def build_story(identity, mood, opening, beats):
    """Both authored and generated scripts use the same cues and validation."""
    lines, expressions = [], []
    stops = (*BEAT_TIMES[1:], DURATION)
    for start, stop, beat in zip(BEAT_TIMES, stops, beats, strict=True):
        _, _, speaker, text, dad_face, son_face = beat
        if speaker not in ('DAD', 'SON') or not isinstance(text, str) or not 1 <= len(text.strip()) <= 24:
            raise ValueError(f'Invalid dialogue in {identity}')
        if dad_face is not None and dad_face not in dad2.EXPRESSIONS:
            raise ValueError(f'Unknown Dad expression in {identity}')
        if son_face is not None and son_face not in son2.EXPRESSIONS:
            raise ValueError(f'Unknown son expression in {identity}')
        lines.append((start, stop - .04, speaker, text.strip()))
        expressions.append((dad_face, son_face))
    episode = Episode(_track(dad2.MOVES, beats, 0), _track(son2.MOVES, beats, 1),
                      tuple(lines), LIGHTS[mood])
    return Story(identity, mood, opening, episode, tuple(expressions))


def _repeat_cost(candidate, recent):
    """Rank exact reuse before partial overlap. Recent entries are newest first."""
    lines, moves = candidate['lines'], candidate['moves']
    uses = 0
    premise_uses = 0
    last_use = len(recent) + 1
    same_opening = 0
    overlap = 0
    for age, old in enumerate(recent, 1):
        premise = old.get('premise') == candidate['premise']
        premise_uses += premise
        text = old.get('lines', [])
        actions = old.get('moves', [])
        if old.get('story_id') == candidate['story_id'] or text == lines:
            uses += 1
            last_use = min(last_use, age)
        if age > 6:
            continue
        hook = text[:1] == lines[:1]
        pose = actions[:1] == moves[:1]
        if age == 1:
            same_opening = int(premise) + int(hook) + int(pose)
        # A shared setup or punchline matters more than a single shared beat.
        shared_lines = sum(line in text for line in lines)
        shared_actions = sum(a == b for a, b in zip(moves, actions))
        overlap += (7 - age) * (
            6 * premise + 4 * hook + 4 * pose + 2 * shared_lines + shared_actions
            + 4 * (text[2:] == lines[2:]) + 5 * (actions == moves)
        )
    # Prefer unused scripts. Once exhausted, keep at least six intervening
    # posts where possible and distribute repeats across the catalog.
    return (uses > 0, max(0, 7 - last_use), uses, same_opening, premise_uses, overlap, -last_use)


def _vary_opening_gesture(story, recent):
    """If the winning script repeats a quiet reaction, vary Dad's listening pose."""
    previous = next((old['moves'][0] for old in recent
                     if old.get('moves') and old['moves'][0]), None)
    episode = story.episode
    first = episode.father.cues[0][1]
    pair = f'{first}|{episode.son.cues[0][1]}'
    # Preserve dance steps, phone actions and other gestures the dialogue relies on.
    compatible = ('listen', 'think', 'nod', 'idle')
    if pair != previous or first not in compatible:
        return story
    following = episode.father.cues[1:]
    alternate = next(name for name in compatible
                     if name != first and (not following or name != following[0][1]))
    # Only change the first beat, even if the original pose was held for two lines.
    if not following or following[0][0] > BEAT_TIMES[1]:
        following = ((BEAT_TIMES[1], first), *following)
    track = Track(dad2.MOVES, ((0, alternate), *following))
    return replace(story, episode=replace(episode, father=track))


def plan_next(mood, reels):
    """Choose a script from the requested mood without changing publication history."""
    if reels is None:
        reels = []
    if not isinstance(reels, list) or any(not isinstance(r, dict) for r in reels):
        raise ValueError('Expected a list of Reel records')
    mood = normalize_mood(mood)
    count = sum(normalize_mood(r.get('song_mood')) == mood for r in reels)
    entries = history_entries(reels)
    if not entries:
        return generate_story(mood, len(reels), mood_index=count)
    recent = entries[::-1]
    size = sum(len(setups) * len(endings) for _, setups, endings in CATALOG[mood])
    # The original mood rotation resolves ties without randomness.
    candidates = (generate_story(mood, len(reels), mood_index=count + i) for i in range(size))
    best = min(candidates, key=lambda story: _repeat_cost(story_record(story), recent))
    best = _vary_opening_gesture(best, recent)
    return replace(best, opening=select_opening(len(reels), entries, best.story_id))

