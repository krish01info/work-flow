"""Small, JSON-safe signatures for matching previously published stories."""
import re

import dad2
import son2
from openings import LIGHTING, LOCATIONS, PALETTES, SHOTS


_STYLES = {
    "location": LOCATIONS, "palette": PALETTES,
    "shot": SHOTS, "lighting": LIGHTING,
}
_MOODS = {"love", "sad", "party", "hype", "devotional", "unknown"}


def _key(value):
    return value.strip().casefold() if isinstance(value, str) else ""


def normalize_line(text):
    """Ignore case, spacing and punctuation, including curly apostrophes."""
    text = _key(text).replace("'", "").replace("’", "")
    return " ".join(re.findall(r"[^\W_]+", text))


def _move_at(track, t):
    # At a cue boundary the pose being faded in may still have zero weight.
    return next(name for start, name in reversed(track.cues) if start <= t)


def story_record(story):
    """Keep music-only reactions separate from the four dialogue beats."""
    episode = story.episode

    def pair_at(t):
        return f"{_move_at(episode.father, t)}|{_move_at(episode.son, t)}"

    record = {
        "story_id": story.story_id,
        "mood": story.mood,
        "premise": story.story_id.split("/")[1],
        "lines": [normalize_line(text) for _, _, _, text in episode.lines],
        "moves": [pair_at(t) for t, *_ in episode.lines],
        **{key: getattr(story.opening, key) for key in _STYLES},
    }
    if story.duration > 8:
        record["extended_moves"] = [pair_at(t) for t in range(8, story.duration, 2)]
    return record


def _move_pair(value):
    dad, _, son = _key(value).partition("|")
    dad, son = dad.strip(), son.strip()
    if dad in dad2.MOVES and son in son2.MOVES:
        return f"{dad}|{son}"
    return ""


def _entry(raw):
    # Preserve useful fields even if another field is missing or malformed.
    entry = {}
    identity = _key(raw.get("story_id"))
    if re.fullmatch(r"[a-z]+/[a-z][a-z0-9_]*/[0-9]+-[0-9]+", identity):
        mood, premise, _ = identity.split("/")
        if mood in _MOODS:
            entry.update(story_id=identity, mood=mood, premise=premise)
    mood = _key(raw.get("mood"))
    if mood in _MOODS:
        entry.setdefault("mood", mood)
    premise = _key(raw.get("premise"))
    if re.fullmatch(r"[a-z][a-z0-9_]*", premise):
        entry.setdefault("premise", premise)
    for key, choices in _STYLES.items():
        value = _key(raw.get(key))
        if value in choices:
            entry[key] = value
    for key, clean in (("lines", normalize_line), ("moves", _move_pair)):
        values = raw.get(key)
        if isinstance(values, (list, tuple)):
            cleaned = [clean(value) for value in values[:4]]
            if any(cleaned):
                entry[key] = cleaned
    return entry


def history_entries(reels):
    """Read valid V2 metadata in the history's oldest-to-newest append order."""
    entries = []
    if isinstance(reels, (list, tuple)):
        for reel in reels:
            raw = reel.get("v2_story") if isinstance(reel, dict) else None
            if isinstance(raw, dict):
                entry = _entry(raw)
                if entry:
                    entries.append(entry)
    return entries
