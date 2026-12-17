"""Song identity, chart matching, and mood classification for the Reel pipeline."""

import re
from typing import Optional


def normalize_text(s: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", s.lower())).strip()


def song_key(track: dict, lastfm: Optional[dict] = None) -> str:
    """
    Build a stable deduplication key for a track.
    Hierarchy: Meta audio ID > MusicBrainz ID (from Last.fm) > normalised text.
    """
    meta_id = track.get("audio_id") or track.get("id")
    if meta_id:
        return f"meta:{meta_id}"
    if lastfm and lastfm.get("mbid"):
        return f"mbid:{lastfm['mbid']}"
    return _text_key(track)


def track_artist(track: dict) -> str:
    """Meta's /ig_audio returns the artist as `display_artist`, not `artist`."""
    return (track.get("artist") or track.get("display_artist") or "").strip()


def _text_key(track: dict) -> str:
    title  = normalize_text(track.get("title") or track.get("name") or "")
    if not title:
        # An artist alone is not a song identity; all_song_keys skips this key.
        return "text:|"
    # Meta's catalog sends display_artist. Older keys saved with a blank artist
    # no longer block a same-titled song by a named artist (user decision).
    artist = normalize_text(track_artist(track))
    return f"text:{title}|{artist}"


def all_song_keys(track: dict, lastfm: Optional[dict] = None) -> set:
    """
    Every identity tier for a track. Used for both the used-song check and
    for recording a published song, so the same song re-listed under a new
    Meta audio ID is still caught by its MBID or title|artist key.
    """
    keys = set()
    meta_id = track.get("audio_id") or track.get("id")
    if meta_id:
        keys.add(f"meta:{meta_id}")
    if lastfm and lastfm.get("mbid"):
        keys.add(f"mbid:{lastfm['mbid']}")
    text = _text_key(track)
    if text != "text:|":          # skip empty title+artist
        keys.add(text)
    return keys


def chart_title_key(title: str) -> str:
    """Normalise a song title for cross-source matching: drops
    '(feat. ...)', '[From ...]', ' - Remix' tails and punctuation."""
    t = re.sub(r"[\(\[][^)\]]*[\)\]]", " ", title or "")
    t = re.sub(r"\s+-\s+.*$", " ", t)
    t = re.sub(r"\bfeat\.?.*$|\bft\.?.*$", " ", t, flags=re.I)
    return normalize_text(t)


def is_library_track(track: dict) -> bool:
    """Meta Sound Collection track (royalty-free, downloadable) rather than
    a licensed song: it has a download_url and no in-app preview link."""
    return bool(track.get("download_url")) and not track.get("on_platform_audio_preview_link")


def _artist_names(artist: str) -> set:
    """{'anirudh ravichander', 'deepthi suresh'} from a joined artist string."""
    parts = re.split(r",|&| x | and | feat\.?| ft\.?", artist or "", flags=re.I)
    return {normalize_text(p) for p in parts if normalize_text(p)}


def chart_score(track: dict, chart_index: dict) -> tuple:
    """(0–1 score, match dict or None). #1 on a chart → 1.0, last → ~0.3.
    Title and artist must both match; instrumentals and covers never do."""
    title = track.get("title") or track.get("name") or ""
    if re.search(r"instrumental|karaoke|cover|reels sound", title, re.I):
        return 0.0, None
    key    = chart_title_key(title)
    names  = _artist_names(track_artist(track))
    hit    = next(
        (h for h in (chart_index.get(key) or []) if names & _artist_names(h["artist"])),
        None,
    ) if key else None
    if not hit:
        return 0.0, None
    return 1.0 - 0.7 * (hit["rank"] - 1) / max(hit["size"] - 1, 1), hit


# Song mood picks the clip (see choose_clip). Devotional cues take priority,
# followed by explicit heartbreak cues, metadata and then other title clues.
MOOD_ORDER = ("devotional", "sad", "love", "hype", "party")
_HEARTBREAK_WORDS = {
    "heartbreak", "heartbroken", "breakup", "bewafa", "bewafai", "judaai",
    "judai", "toota", "tuta", "toot", "टूटा", "बेवफा", "जुदाई",
}
_MOOD_TAGS = {
    "devotional": {"devotional", "bhakti", "bhajan", "aarti", "spiritual", "gospel"},
    "sad": {
        "sad", "emo", "melancholy", "melancholic", "depressing", "heartbreak",
        "heartbroken", "breakup", "emotional", "lonely", "crying", "sad songs",
        "sadcore", "midwest emo",
    },
    "love": {
        "love", "romantic", "love songs", "romance", "bollywood romantic",
        "love song",
    },
    "hype": {
        "phonk", "drift phonk", "trap", "drill", "rage", "hip-hop", "rap",
        "hip-hop/rap", "punjabi pop",
    },
    "party": {
        "party", "dance", "edm", "house", "club", "dance pop", "dance-pop",
    },
}
_MOOD_WORDS = {
    "devotional": {
        "bhajan", "aarti", "chalisa", "mantra", "bhakti", "stuti", "vandana",
        "katha", "chhath", "chhathi", "maiya", "laxmi", "lakshmi",
        "भजन", "आरती", "भक्ति", "चालीसा", "छठ",
    },
    "sad": {
        # English
        "sad", "cry", "crying", "tears", "alone", "lonely", "goodbye",
        "broken", "hurt", "pain", "lost", "without", "gone", "empty", "sorry",
        "die", "dying", "ghost", "cold",
        # Hindi / Urdu / Punjabi (romanised)
        "tanha", "tanhai", "yaad", "yaadein", "दर्द", "आँसू",
        "dard", "aansu", "rona", "tadap", "bichad", "bichhad", "alvida",
        "khamoshi", "adhura", "adhoore", "barbaad", "gham",
        "akela", "door", "dooriyan", "kho", "bekhayali", "kabira", "channa",
    },
    "love": {
        "love", "lover", "baby", "heart", "kiss", "eyes", "darling",
        "ishq", "pyaar", "pyar", "mohabbat", "dil", "jaan", "tera", "teri",
        "sajna", "mahiya", "raanjhana", "humsafar", "tum", "kesariya",
        "इश्क", "इश्क़", "प्यार", "मोहब्बत",
    },
    "hype": {"villain", "phonk", "rage", "war", "demon", "gangsta", "workout", "gym"},
    "party": {
        "party", "dance", "nachna", "nacho", "thumka", "daru", "sharaab",
        "holi", "dj", "naacho", "nach", "नाच", "पार्टी",
    },
}


def _mood_labels(values) -> set[str]:
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, (list, tuple, set)):
        return set()
    return {v.strip().lower() for v in values if isinstance(v, str)}


def song_mood(track: dict, chart_hit: Optional[dict] = None) -> str:
    lastfm = track.get("_lastfm") or {}
    tags = _mood_labels(lastfm.get("tags") if isinstance(lastfm, dict) else None)
    tags |= _mood_labels((chart_hit or {}).get("genres"))
    title = track.get("title") or track.get("name") or ""
    # Preserve Devanagari vowel signs and treat punctuation as a word break.
    words = set(re.findall(r"[a-z]+|[\u0900-\u0963]+", str(title).lower()))
    if tags & _MOOD_TAGS["devotional"] or words & _MOOD_WORDS["devotional"]:
        return "devotional"
    if words & _HEARTBREAK_WORDS:
        return "sad"
    for mood in MOOD_ORDER:
        if tags & _MOOD_TAGS[mood]:
            return mood
    for mood in MOOD_ORDER:
        if words & _MOOD_WORDS[mood]:
            return mood
    return "unknown"
