"""Shared catalog lookup and track checks for the Reel song selectors."""

import math
from collections.abc import Callable
from typing import Any

import requests

from song_metadata import all_song_keys, clean_song_title, match_tokens, primary_artist

# Original-sound clips: length limits and version labels that mean the clip
# is not the song as people know it. A label that is part of the chart title
# itself (e.g. a song called "Live Forever") does not count.
CLIP_MIN_SECONDS = 8.0
CLIP_MAX_SECONDS = 30.0
CLIP_TARGET_SECONDS = 15.0
_BANNED_LABELS = [
    ("remix",), ("rmx",), ("instrumental",), ("sped", "up"), ("speed", "up"),
    ("slowed",), ("reverb",), ("nightcore",), ("cover",), ("karaoke",),
    ("edit",), ("mashup",), ("bootleg",), ("live",), ("acoustic",), ("freestyle",),
]
# Words a clean "Song - Artist" title may still carry.
_CREDIT_WORDS = {"feat", "ft", "featuring", "by", "x", "and", "with"}
# Apple does not tag every holiday song with a Holiday genre, so well-known
# holiday titles are listed too. Broad words like "snow" or "winter" are not.
_SEASONAL_PHRASES = [
    ("christmas",), ("xmas",), ("santa",), ("jingle", "bell"), ("jingle", "bells"),
    ("silent", "night"), ("mistletoe",), ("sleigh", "ride"), ("let", "it", "snow"),
    ("snowman",), ("rudolph",), ("reindeer",), ("feliz", "navidad"), ("holly", "jolly"),
    ("deck", "the", "halls"), ("frosty",), ("winter", "wonderland"), ("navidad",),
    ("fairytale", "of", "new", "york"), ("one", "more", "sleep"), ("stop", "the", "cavalry"),
    ("underneath", "the", "tree"), ("most", "wonderful", "time"),
]


def _has_phrase(words: list[str], phrase) -> bool:
    n = len(phrase)
    return n > 0 and any(tuple(words[i:i + n]) == tuple(phrase)
                         for i in range(len(words) - n + 1))


def _phrase_spans(words: list[str], phrase) -> list[set[int]]:
    """Every place the phrase occurs, as sets of word positions."""
    n, phrase = len(phrase), list(phrase)
    if not n:
        return []
    return [set(range(i, i + n)) for i in range(len(words) - n + 1)
            if words[i:i + n] == phrase]


def is_seasonal(name: str, genres=()) -> bool:
    """Christmas and holiday songs, skipped all year."""
    if any("holiday" in str(g).casefold() or "christmas" in str(g).casefold()
           for g in genres or ()):
        return True
    words = match_tokens(name)
    return any(_has_phrase(words, p) for p in _SEASONAL_PHRASES)


def judge_clip(clip: dict, song: str, artist: str) -> tuple[int | None, str]:
    """Return (quality, reason). quality None means rejected.

    0: title is just song and artist; 1: plus credited collaborators;
    2: song and artist plus other words.
    """
    if not (clip.get("audio_id") or clip.get("id")):
        return None, "no audio ID"
    seconds = duration_seconds(clip)
    if seconds is None:
        return None, "no length"
    if seconds < CLIP_MIN_SECONDS or seconds > CLIP_MAX_SECONDS:
        return None, f"length {seconds:.1f}s outside {CLIP_MIN_SECONDS:g}-{CLIP_MAX_SECONDS:g}s"

    words = match_tokens(clip.get("title") or "")
    song_words = match_tokens(clean_song_title(song))
    full_artist = match_tokens(artist)
    lead_artist = match_tokens(primary_artist(artist))
    if not song_words or not lead_artist:
        return None, "chart entry has no song or artist"
    song_spans = _phrase_spans(words, song_words)
    if not song_spans:
        return None, "song name not in title"
    # The artist must be credited in words other than the song name itself,
    # so a clip titled just "Bad Company" doesn't count for Bad Company's song.
    artist_spans = _phrase_spans(words, full_artist) + _phrase_spans(words, lead_artist)
    pair = next(((s, a) for s in song_spans for a in artist_spans if not s & a), None)
    if pair is None:
        return None, "artist not in title"
    song_span, artist_span = pair
    # A version label only counts when it sits outside the song and artist
    # names: "Live Forever" is fine, "Live Forever Live" is a live version.
    for label in _BANNED_LABELS:
        if any(not (hit <= song_span or hit <= artist_span)
               for hit in _phrase_spans(words, label)):
            return None, f"labelled '{' '.join(label)}'"

    extra = [w for i, w in enumerate(words)
             if i not in song_span and i not in artist_span and w not in _CREDIT_WORDS]
    if not extra:
        return 0, "clean title"
    if set(extra) <= set(full_artist):
        return 1, "title with collaborators"
    return 2, "title with extra words"


def pick_clip(clips: list[dict], song: str, artist: str, used_keys=frozenset()):
    """Best qualifying clip and every clip's verdict, in Meta's order.

    Clips whose audio ID was already published are rejected. Cleanest title
    first, then the length closest to 15 s, then Meta's order.
    """
    used = set(used_keys)
    verdicts, best, best_key = [], None, None
    for index, clip in enumerate(clips):
        audio_id = clip.get("audio_id") or clip.get("id")
        if audio_id and f"meta:{audio_id}" in used:
            verdicts.append((clip, None, "already posted"))
            continue
        quality, reason = judge_clip(clip, song, artist)
        verdicts.append((clip, quality, reason))
        if quality is None:
            continue
        key = (quality, abs(duration_seconds(clip) - CLIP_TARGET_SECONDS), index)
        if best_key is None or key < best_key:
            best, best_key = clip, key
    return best, verdicts


def chart_song_keys(name: str, artist: str) -> set[str]:
    """History keys for every spelling of a chart song: with and without
    credit brackets, and with the full or lead artist."""
    keys: set[str] = set()
    for title in (name, clean_song_title(name)):
        for who in (artist, primary_artist(artist)):
            keys |= all_song_keys({"title": title, "artist": who})
    return keys


def international_hits(charts: dict[str, list], used_keys: set[str] = frozenset()) -> list[dict]:
    """Chart songs in best-rank order across countries, without repeats.

    charts maps a country code to Apple's chart results, in the order the
    countries should win ties. Seasonal and already-published songs are
    left out.
    """
    order = {cc: i for i, cc in enumerate(charts)}
    rows = []
    for cc, results in charts.items():
        for rank, item in enumerate(results or [], start=1):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            artist = str(item.get("artistName") or item.get("artist") or "").strip()
            genres = [g.get("name") if isinstance(g, dict) else g
                      for g in item.get("genres") or [] if isinstance(g, (dict, str))]
            if name and artist:
                rows.append({"name": name, "artist": artist, "genres": genres,
                             "country": cc, "rank": rank})
    rows.sort(key=lambda r: (r["rank"], order[r["country"]]))

    def identity(row):
        return (tuple(match_tokens(clean_song_title(row["name"]))),
                tuple(match_tokens(primary_artist(row["artist"]))))

    # One country's chart may tag a song "Holiday" while another doesn't, and
    # each country may spell the title differently ("Song" vs "Song (feat. X)"),
    # so genres and history keys are pooled across all spellings of a song.
    genres_by_song: dict = {}
    keys_by_song: dict = {}
    for row in rows:
        key = identity(row)
        genres_by_song.setdefault(key, []).extend(row["genres"])
        keys_by_song.setdefault(key, set()).update(chart_song_keys(row["name"], row["artist"]))

    used = set(used_keys)
    hits, seen = [], set()
    for row in rows:
        key = identity(row)
        if key in seen:
            continue
        seen.add(key)
        if is_seasonal(row["name"], genres_by_song[key]) or keys_by_song[key] & used:
            continue
        hits.append(row)
    return hits


def clip_search_query(song: str, artist: str) -> str:
    return f"{clean_song_title(song)} {primary_artist(artist)}".strip()


def _parse_catalog(result: Any) -> list[dict]:
    raw = None
    if isinstance(result, dict):
        raw = result.get("audio") or result.get("data") or result.get("items")
    elif isinstance(result, list):
        raw = result
    return [
        item for item in (raw or [])
        if isinstance(item, dict) and (item.get("audio_id") or item.get("id"))
    ]


def fetch_meta_catalog(
    graph_get: Callable[[str, dict[str, Any]], Any],
    *,
    user_id: str | None,
    audio_type: str,
    limit: int,
    max_pages: int,
    status: dict | None = None,
    search_query: str | None = None,
) -> list[dict]:
    """Fetch catalog pages in rank order, keeping each audio ID once.

    status["complete"] is True only when the last page read reported no
    further page (no cursor, or no paging.next). A failed later page, or
    stopping at the page limit or on a page of repeats while Meta still
    offers paging.next, leaves it False, so manual title search can tell.
    """
    params = {"ig_user_id": user_id, "audio_type": audio_type, "limit": limit}
    if search_query:
        params["search_query"] = search_query
    tracks, seen = [], set()
    complete = False
    for page in range(max(max_pages, 1)):
        try:
            result = graph_get("/ig_audio", dict(params))
        except (RuntimeError, requests.RequestException):
            # A later page failing (API error or network blip) keeps earlier pages.
            if page == 0:
                raise
            print(f"  [CATALOG] page {page + 1} failed — keeping {len(tracks)}")
            complete = False
            break

        new = 0
        for track in _parse_catalog(result):
            audio_id = str(track.get("audio_id") or track.get("id"))
            if audio_id not in seen:
                seen.add(audio_id)
                tracks.append(track)
                new += 1
        paging = (result.get("paging") or {}) if isinstance(result, dict) else {}
        paging = paging if isinstance(paging, dict) else {}
        after = (paging.get("cursors") or {}).get("after") if isinstance(
            paging.get("cursors"), dict) else None
        # Graph API marks a further page with paging.next; a cursor alone can
        # also appear on the last page. Fetching still follows the cursor.
        # Complete only when Meta advertises no further page, even if a
        # next link arrives without a cursor this client could follow.
        complete = not paging.get("next")
        if not after:
            break
        if not new:
            break
        params["after"] = after
    if status is not None:
        status["complete"] = complete
    return tracks


def _positive_seconds(value: Any, scale: float) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        seconds = float(value) / scale
    except (TypeError, ValueError):
        return None
    return seconds if math.isfinite(seconds) and seconds > 0 else None


def duration_seconds(track: dict) -> float | None:
    """Return a usable positive duration, preferring the millisecond fields.

    Numeric strings are accepted. Missing, zero, negative, non-numeric and
    non-finite values are skipped so the next field (or None) is used.
    """
    for field, scale in (("duration_in_ms", 1000.0), ("duration_ms", 1000.0), ("duration", 1.0)):
        seconds = _positive_seconds(track.get(field), scale)
        if seconds is not None:
            return seconds
    return None


def is_used_song(track: dict, used_keys: set[str], lastfm: dict | None = None) -> bool:
    """Check all available identity keys against previously published songs."""
    return bool(all_song_keys(track, lastfm) & used_keys)
