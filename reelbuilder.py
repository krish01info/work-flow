import os
import re
import sys
import time
import json
import math
import random
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TypedDict, Optional, Dict, Any, List

import requests
from dotenv import load_dotenv
from langgraph.graph import StateGraph, END

import reel_history
import reel_insights
from drive_client import DriveClient, build_drive_service as _drive_service
from instagram_graph import InstagramGraphClient
from song_metadata import (
    normalize_text as _normalise,
    song_key as _song_key,
    track_artist as _artist,
    all_song_keys as _all_song_keys,
    chart_title_key as _title_key,
    is_library_track as _is_library_track,
    chart_score as _chart_score,
    MOOD_ORDER as _MOOD_ORDER,
    song_mood as _song_mood,
    primary_artist as _primary_artist,
)
from song_selection import (
    CLIP_MAX_SECONDS,
    CLIP_MIN_SECONDS,
    chart_song_keys,
    clip_search_query,
    duration_seconds,
    fetch_meta_catalog,
    international_hits,
    is_used_song,
    pick_clip,
)


# ============================================================
# CONFIG
# ============================================================

load_dotenv()

GRAPH_VERSION = os.getenv("META_GRAPH_VERSION", "v24.0")

IG_USER_ID = os.getenv("INSTAGRAM_USER_ID")
META_ACCESS_TOKEN = os.getenv("META_ACCESS_TOKEN")

ASSET_VIDEO = os.getenv("ASSET_VIDEO", "asset.mp4")
OUTPUT_VIDEO = os.getenv("OUTPUT_VIDEO", "final_reel.mp4")
REEL_RENDERER = os.getenv("REEL_RENDERER", "clips").strip().lower()

CAPTION = os.getenv("INSTAGRAM_CAPTION", "")

# Seconds cut from the very start of the asset. The clip opens on ~0.5 s of
# a dark, closed door — dead air in the most important second of a Reel.
# All other timings below are measured AFTER this trim (= reel time).
ASSET_TRIM_START = float(os.getenv("ASSET_TRIM_START", "0.5"))

# When the catalog song comes in. The dad's line ends ~3.0 s into the
# trimmed clip, so the song lands right after it instead of waiting till 5 s.
MUSIC_START_SECONDS = float(
    os.getenv("MUSIC_START_SECONDS", "3.3")
)

# The section that should loop forever after the original asset ends.
LOOP_START_SECONDS = float(
    os.getenv("LOOP_START_SECONDS", "9.0")
)

# Output video settings
WIDTH = int(os.getenv("VIDEO_WIDTH", "1080"))
HEIGHT = int(os.getenv("VIDEO_HEIGHT", "1920"))
FPS = int(os.getenv("VIDEO_FPS", "30"))

# Volume boost for the clip's own audio before the song comes in. A clip
# can override it with "audio_boost" in the clips manifest.
# 1.0 = original level, 1.5 = 50% louder, 2.0 = twice as loud.
ASSET_AUDIO_BOOST = float(os.getenv("ASSET_AUDIO_BOOST", "1.8"))

# Meta Audio API
AUDIO_TYPE = "music"
AUDIO_LIMIT = int(os.getenv("AUDIO_LIMIT", "50"))
# Follow Meta's paging cursor for a bigger candidate pool (if it pages).
AUDIO_MAX_PAGES = int(os.getenv("AUDIO_MAX_PAGES", "4"))
# Longer tracks are kathas, jukeboxes and mixes, not songs people reel to.
MAX_SONG_SECONDS = int(os.getenv("MAX_SONG_SECONDS", "480"))

# International clips. Catalog music plays from the start of the track, so
# short Reels miss the main part of long songs. Short original-sound clips
# of international chart hits start at the catchy part, so automatic runs
# try them first and fall back to catalog music. INTL_CLIPS=false turns
# this off.
INTL_CLIPS_ENABLED = os.getenv("INTL_CLIPS", "true").strip().lower() != "false"
INTL_CHART_COUNTRIES = [
    c.strip().lower()
    for c in os.getenv("INTL_CHART_COUNTRIES", "us,gb,ca,au").split(",")
    if c.strip()
]
INTL_MAX_SEARCHES = int(os.getenv("INTL_MAX_SEARCHES", "30"))
INTL_SEARCH_GAP_SECONDS = float(os.getenv("INTL_SEARCH_GAP_SECONDS", "2"))
INTL_TIME_BUDGET_SECONDS = float(os.getenv("INTL_TIME_BUDGET_SECONDS", "180"))
# Graph API throttling codes: stop searching instead of retrying.
_RATE_LIMIT_CODES = (4, 17, 32, 613)

# Publishing
SHARE_TO_FEED = os.getenv(
    "SHARE_TO_FEED",
    "false"
).lower() == "true"

# IMPORTANT:
# Keep false until you have confirmed the exact Meta audio
# attachment parameter available to your app/version.
PUBLISH_REEL = (
    os.getenv("PUBLISH_REEL", "false").lower() == "true"
)

# Public URL for the generated video.
#
# Example:
# https://your-public-host.com/final_reel.mp4
#
# Meta needs to be able to fetch this URL.
VIDEO_PUBLIC_URL = os.getenv("VIDEO_PUBLIC_URL")

# Optional configurable audio attachment field.
#
# DO NOT assume this is valid.
#
# Example only:
# META_AUDIO_CREATE_FIELD=audio_id
#
# The code will only use this if explicitly supplied.
META_AUDIO_CREATE_FIELD = os.getenv(
    "META_AUDIO_CREATE_FIELD",
    ""
).strip()

# Last.fm API key (optional — set as GitHub secret LASTFM_API_KEY)
LASTFM_API_KEY = os.getenv("LASTFM_API_KEY", "").strip()
# Total time allowed for new Last.fm lookups in one run. Enrichment is
# optional, so slow responses must not eat into rendering and publishing.
LASTFM_TIME_BUDGET_SECONDS = float(os.getenv("LASTFM_TIME_BUDGET_SECONDS", "180"))

# Longest wait for Instagram to finish processing the uploaded video.
CONTAINER_MAX_WAIT_SECONDS = 15 * 60

# ── Scoring weights (must sum to 1.0) ─────────────────────
# Override via env vars in generate-video.yml if needed.
# Meta's "trending" list is regional (it was returning Bhojpuri/folk tracks),
# so F pushes selection toward songs that are big on real charts. G (mood)
# no longer favours sad songs: every mood now has its own clip.
W_TREND_RANK        = float(os.getenv("W_TREND_RANK",        "0.15"))
W_RANK_MOVEMENT     = float(os.getenv("W_RANK_MOVEMENT",     "0.10"))
W_TREND_PERSISTENCE = float(os.getenv("W_TREND_PERSISTENCE", "0.05"))
W_ACCOUNT_PERF      = float(os.getenv("W_ACCOUNT_PERF",      "0.15"))
W_EXTERNAL_POP      = float(os.getenv("W_EXTERNAL_POP",      "0.05"))
W_CHART_MATCH       = float(os.getenv("W_CHART_MATCH",       "0.30"))
W_MOOD_FIT          = float(os.getenv("W_MOOD_FIT",          "0.20"))

# Apple Music "most played" charts used as the viral signal (no API key).
# Comma-separated ISO country codes, e.g. "in,us,gb".
CHART_COUNTRIES = [
    c.strip().lower()
    for c in os.getenv("CHART_COUNTRIES", "in,us").split(",")
    if c.strip()
]
CHART_SIZE = int(os.getenv("CHART_SIZE", "100"))
EXPLORATION_RATE    = float(os.getenv("EXPLORATION_RATE",    "0.10"))

_W_SUM = (
    W_TREND_RANK + W_RANK_MOVEMENT + W_TREND_PERSISTENCE
    + W_ACCOUNT_PERF + W_EXTERNAL_POP + W_CHART_MATCH + W_MOOD_FIT
)
if abs(_W_SUM - 1.0) > 0.01:
    print(
        f"[WARNING] Scoring weights sum to {_W_SUM:.3f}, not 1.0. "
        "Scores will still rank correctly but totals won't be 0–1."
    )

# Reel cover frame, in ms of the final reel. Default = son on the rug with
# the dad in the lit doorway — the most striking frame — instead of
# whatever (often dark) frame Instagram picks.
THUMB_OFFSET_MS = int(os.getenv("THUMB_OFFSET_MS", "8000"))

# ── Framing of the asset clip ──
# When the camera leaves the dad and starts panning over the son's room.
SON_SHOT_START = float(os.getenv("SON_SHOT_START", "4.5"))
# Horizontal slice of the source (0–1) kept for the son shot. The pan
# covers the son, laptop and doorway, which is too wide for a 9:16 crop,
# so this slice is shown full-width over a blurred copy of the frame.
SON_CROP_X0 = float(os.getenv("SON_CROP_X0", "0.25"))
SON_CROP_X1 = float(os.getenv("SON_CROP_X1", "0.80"))

# ── Mood clips ──
# One clip per song mood (sad / love / hype / party / unknown), each with
# its own timings, framing and cover frame. Unknown songs rotate through
# available clips. Without a manifest, ASSET_VIDEO and the
# settings above are used as the only clip.
CLIPS_MANIFEST = Path(os.getenv("CLIPS_MANIFEST", "assets/clips/clips.json"))


# Music history persistence
MUSIC_HISTORY_PATH       = Path("assets/music_history.json")
_USED_SONGS_LEGACY       = Path("assets/used_songs.json")
LASTFM_CACHE_TTL_DAYS    = int(os.getenv("LASTFM_CACHE_TTL_DAYS", "7"))
CANDIDATE_HISTORY_WINDOW = int(os.getenv("CANDIDATE_HISTORY_WINDOW", "10"))

# Selection mode
# "auto"   — intelligent scoring pipeline (default / scheduled runs)
# "manual" — caller supplies an Instagram audio ID or song title
# A song in MANUAL_AUDIO_ID selects manual mode unless SELECTION_MODE is set.
def _selection_mode(env=os.environ) -> str:
    """Explicit SELECTION_MODE wins; otherwise a given song means manual."""
    explicit = env.get("SELECTION_MODE", "").strip().lower()
    if explicit:
        return explicit
    return "manual" if env.get("MANUAL_AUDIO_ID", "").strip() else "auto"


MANUAL_AUDIO_ID = os.getenv("MANUAL_AUDIO_ID", "").strip()
SELECTION_MODE  = _selection_mode()


def _utcnow() -> datetime:
    """Current UTC time without tzinfo, matching the saved history format."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ============================================================
# VALIDATION
# ============================================================

def require_env(name: str) -> str:
    value = os.getenv(name)

    if not value:
        raise RuntimeError(
            f"Missing environment variable: {name}"
        )

    return value


def validate_environment():
    missing = []

    for name in [
        "INSTAGRAM_USER_ID",
        "META_ACCESS_TOKEN",
    ]:
        if not os.getenv(name):
            missing.append(name)

    if missing:
        raise RuntimeError(
            "Missing environment variables:\n"
            + "\n".join(f"  - {x}" for x in missing)
        )

    if REEL_RENDERER == "v2":
        for binary in ("ffmpeg", "ffprobe"):
            if not shutil.which(binary):
                raise RuntimeError(f"V2 requires {binary}")
        if not Path("assets/Anton-Regular.ttf").is_file():
            raise FileNotFoundError("V2 requires assets/Anton-Regular.ttf")
        return
    if REEL_RENDERER != "clips":
        raise ValueError("REEL_RENDERER must be clips or v2")
    missing_clips = [
        c["file"] for c in load_clips()["clips"]
        if not Path(c["file"]).exists()
    ]
    if missing_clips:
        raise FileNotFoundError(
            "Clip video(s) do not exist:\n"
            + "\n".join(f"  - {x}" for x in missing_clips)
        )


# ============================================================
# GRAPH STATE
# ============================================================

class ReelState(TypedDict, total=False):

    asset_video: str
    output_video: str

    asset_duration: float
    final_duration: float

    audio_id: str
    audio_title: str
    audio_metadata: Dict[str, Any]
    audio_duration: float

    video_public_url: str
    drive_file_id: str

    container_id: str
    media_id: str
    published_at: str

    caption: str
    caption_hook: str

    status: str
    error: str

    # ── New keys added by music-selection system ───────────
    selected_score:      float   # final score (None for manual)
    selection_reason:    str     # scoring breakdown or "manual"
    selection_mode:      str     # "auto" | "manual"
    last_candidate_keys: list    # all candidate keys from this run

    song_mood:           str     # sad | love | hype | party | devotional | unknown
    audio_type:          str     # music | original_sound
    audio_source:        str     # intl_chart | music | manual
    chart_country:       str     # chart that listed an international clip's song
    chart_rank:          int
    clip_title:          str     # the clip's own title as typed by its uploader
    clip:                Dict[str, Any]   # manifest entry chosen by choose_clip
    v2_story:            Dict[str, Any]   # only present for a rendered V2 story
    first_comment:       str     # question commented after publish


# ============================================================
# HTTP HELPERS
# ============================================================

GRAPH_BASE = "https://graph.facebook.com"


def graph_get(
    path: str,
    params: Optional[Dict[str, Any]] = None,
    timeout: Optional[float] = None,
):
    client = InstagramGraphClient(GRAPH_BASE, GRAPH_VERSION, META_ACCESS_TOKEN)
    if timeout is None:
        return client.get(path, params)
    return client.get(path, params, timeout=timeout)


def graph_post(
    path: str,
    data: Optional[Dict[str, Any]] = None
):
    return InstagramGraphClient(GRAPH_BASE, GRAPH_VERSION, META_ACCESS_TOKEN).post(path, data)


# ============================================================
# FFMPEG HELPERS
# ============================================================

def run(cmd):
    print("\n$", " ".join(map(str, cmd)))

    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    if result.returncode != 0:
        print(result.stderr)

        raise RuntimeError(
            f"Command failed with exit code "
            f"{result.returncode}"
        )

    return result


def get_video_duration(path: str) -> float:

    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        path,
    ]

    result = run(cmd)

    return float(result.stdout.strip())


def _has_audio_stream(path: str) -> bool:
    result = run([
        "ffprobe", "-v", "error",
        "-select_streams", "a",
        "-show_entries", "stream=index",
        "-of", "csv=p=0",
        path,
    ])
    return bool(result.stdout.strip())


def _video_size(path: str) -> tuple:
    result = run([
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height",
        "-of", "csv=p=0:s=x",
        path,
    ])
    width, height = result.stdout.strip().split("x")[:2]
    return int(width), int(height)


def _cover_crop(path: str, framing: dict) -> str:
    """
    Filter that crops a WIDTH:HEIGHT window out of the source and scales it
    to WIDTH x HEIGHT. center_x / center_y (0–1) place the window; zoom > 1
    crops tighter, e.g. to drop a vignette baked into the frame edges.
    """
    src_w, src_h = _video_size(path)
    aspect = WIDTH / HEIGHT
    zoom   = max(float(framing.get("zoom", 1.0)), 1.0)
    w = int(min(src_w, src_h * aspect) / zoom) // 2 * 2
    h = min(int(w / aspect) // 2 * 2, src_h)
    x = round(src_w * float(framing.get("center_x", 0.5)) - w / 2)
    y = round(src_h * float(framing.get("center_y", 0.5)) - h / 2)
    x = min(max(x, 0), src_w - w)
    y = min(max(y, 0), src_h - h)
    return f"crop={w}:{h}:{x}:{y},scale={WIDTH}:{HEIGHT},setsar=1"


# ============================================================
# MUSIC HISTORY HELPERS
# ============================================================

def load_history() -> dict:
    """Load music_history.json; auto-migrates from used_songs.json on first run."""
    return reel_history.load_history(MUSIC_HISTORY_PATH, _USED_SONGS_LEGACY)


def save_history(history: dict) -> None:
    """Write music_history.json atomically via a temp file."""
    reel_history.save_history(MUSIC_HISTORY_PATH, history)


def _fetch_insights(reel_id: str) -> dict:
    """Fetch Reel insights using the publisher's Graph API wrapper."""
    return reel_insights.fetch_insights(reel_id, graph_get=graph_get)


def _enrich_lastfm(
    title: str,
    artist: str,
    api_key: str,
    deadline: Optional[float] = None,
) -> Optional[dict]:
    """
    Fetch track metadata from Last.fm track.getInfo.
    Returns None on any failure or no match — never raises.
    Does NOT download audio. API key is never logged.
    """
    if not api_key or not title:
        return None

    params = {
        "method":      "track.getInfo",
        "api_key":     api_key,          # never printed
        "artist":      artist,
        "track":       title,
        "format":      "json",
        "autocorrect": 1,
    }

    def _timeout() -> float:
        # Never let one lookup run past the run's Last.fm budget.
        if deadline is None:
            return 10.0
        return max(0.0, min(10.0, deadline - time.monotonic()))

    def _call() -> Optional[dict]:
        try:
            timeout = _timeout()
            if timeout < 1:
                return None
            resp = requests.get(
                "https://ws.audioscrobbler.com/2.0/",
                params=params,
                timeout=timeout,
            )
            if resp.status_code == 429:
                if _timeout() < 3:
                    return None      # no time left to wait and retry
                time.sleep(2)
                resp = requests.get(
                    "https://ws.audioscrobbler.com/2.0/",
                    params=params,
                    timeout=max(_timeout(), 1.0),
                )
            return resp.json()
        except Exception as exc:
            # The message can include the request URL and its API key.
            print(f"  [LASTFM] HTTP error for '{title}': {type(exc).__name__}")
            return None

    body = _call()
    if not isinstance(body, dict) or "error" in body:
        return None
    t = body.get("track")
    if not isinstance(t, dict):
        return None

    def _count(value) -> Optional[int]:
        # Last.fm sends counts as strings; treat anything unusable as missing.
        try:
            number = int(value)
        except (TypeError, ValueError):
            return None
        return number if number > 0 else None

    toptags = t.get("toptags")
    raw_tags = toptags.get("tag") if isinstance(toptags, dict) else None
    if isinstance(raw_tags, dict):      # a single tag arrives as an object
        raw_tags = [raw_tags]
    tags = [
        tag["name"].strip()
        for tag in (raw_tags if isinstance(raw_tags, list) else [])[:5]
        if isinstance(tag, dict) and isinstance(tag.get("name"), str) and tag["name"].strip()
    ]
    album = t.get("album")
    release_date = album.get("releasedate") if isinstance(album, dict) else None
    release_date = (release_date.strip() or None) if isinstance(release_date, str) else None
    mbid = t.get("mbid")

    return {
        "cached_at":    _utcnow().isoformat() + "Z",
        "provider":     "lastfm",
        "mbid":         mbid if isinstance(mbid, str) and mbid else None,
        "playcount":    _count(t.get("playcount")),
        "listeners":    _count(t.get("listeners")),
        "tags":         tags,
        "release_date": release_date,
    }


def _rank_in_previous_run(
    key: str,
    candidate_history: list,
) -> Optional[int]:
    """
    Return the 1-based rank of this song in the most recent stored run,
    or None if it was not present.
    NOTE: call this BEFORE appending the current run to candidate_history.
    """
    if not candidate_history:
        return None
    for c in candidate_history[-1].get("candidates", []):
        if c["key"] == key:
            return c["rank"]   # 1-based
    return None


def _persistence_score(
    key: str,
    candidate_history: list,
    n: int,
) -> float:
    """
    0–1 score: how consistently + highly ranked this song has been
    across the last CANDIDATE_HISTORY_WINDOW runs.
    """
    if not candidate_history:
        return 0.0

    window = candidate_history[-CANDIDATE_HISTORY_WINDOW:]
    rank_scores = []

    for run in window:
        candidates = run.get("candidates", [])
        for c in candidates:
            if c["key"] == key:
                # Score each rank against the size of the list it came from,
                # so a smaller catalog today cannot push this below zero.
                size = max(len(candidates), c["rank"])
                rank_scores.append(1.0 - (c["rank"] - 1) / max(size - 1, 1))
                break

    if not rank_scores:
        return 0.0

    freq           = len(rank_scores) / len(window)                # 0–1
    avg_rank_score = sum(rank_scores) / len(rank_scores)
    return max(0.0, min(1.0, (freq + avg_rank_score) / 2.0))


def _engagement_rate(snapshot: dict) -> Optional[float]:
    reach = reel_insights.valid_number(snapshot.get("reach"))
    actions = [reel_insights.valid_number(snapshot.get(key))
               for key in ("likes", "comments", "shares", "saved")]
    if not reach or None in actions:
        return None
    return sum(actions) / reach


def _performance_tags(metadata: dict) -> set:
    tags = metadata.get("tags") if isinstance(metadata, dict) else None
    if not isinstance(tags, list):
        return set()
    return {tag.strip().lower() for tag in tags if isinstance(tag, str) and tag.strip()}


def _matured_stats(reels: list) -> list:
    """Collect complete engagement rates from comparable 24-hour readings."""
    stats = []
    for r in reels:
        if reel_insights.snapshot_status(r, 24) != "comparable":
            continue
        rate = _engagement_rate(r["snapshot_24h"])
        if rate is not None:
            stats.append((rate, _performance_tags(r.get("external_metadata"))))
    return stats


def _account_perf_score(track: dict, matured: list) -> float:
    """
    0–1 score: how reels with similar songs (sharing a Last.fm tag) have
    performed on this account, relative to the account average.
      0.5 = neutral (no data, no tags, or exactly average)
      1.0 = similar songs got ≥2× the account-average engagement
    Stay neutral until five comparable reels share at least one tag.
    """
    if not matured:
        return 0.5
    account_avg = sum(rate for rate, _ in matured) / len(matured)
    if account_avg <= 0:
        return 0.5

    tags = _performance_tags(track.get("_lastfm"))
    if not tags:
        return 0.5

    similar = [rate for rate, rtags in matured if rtags & tags]
    if len(similar) < 5:
        return 0.5

    relative   = (sum(similar) / len(similar)) / account_avg
    return max(0.0, min(1.0, relative / 2.0))


# ============================================================
# TREND FIT — chart match (F) + mood fit (G)
# ============================================================

def _fetch_apple_chart(country: str, size: int) -> list:
    url = (
        "https://rss.marketingtools.apple.com/api/v2/"
        f"{country}/music/most-played/{size}/songs.json"
    )
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    return resp.json().get("feed", {}).get("results", []) or []


def chart_songs(history: dict, cc: str) -> List[Dict[str, Any]]:
    """Apple Music's most-played songs for one country, best first:
    [{"name", "artist", "genres"}]. Cached in music_history.json for 12 h;
    a failed fetch falls back to the stale cache. Never raises."""
    cache = history.setdefault("chart_cache", {})
    now   = _utcnow()
    entry = cache.get(cc) if isinstance(cache.get(cc), dict) else {}
    try:
        age = now - datetime.fromisoformat(
            entry["cached_at"].replace("Z", "+00:00")
        ).replace(tzinfo=None)
        if age < timedelta(hours=12) and isinstance(entry.get("songs"), list):
            return entry["songs"]
    except (KeyError, AttributeError, TypeError, ValueError):
        pass
    try:
        songs = [
            {
                "name":   r.get("name", ""),
                "artist": r.get("artistName", ""),
                "genres": [
                    g.get("name") for g in (r.get("genres") or [])
                    if isinstance(g, dict) and g.get("name") != "Music"
                ],
            }
            for r in _fetch_apple_chart(cc, CHART_SIZE)
            if isinstance(r, dict)
        ]
        cache[cc] = {"cached_at": now.isoformat() + "Z", "songs": songs}
        return songs
    except Exception as exc:
        print(f"  [CHART] {cc}: fetch failed ({type(exc).__name__}) — using stale cache")
        songs = entry.get("songs")
        return songs if isinstance(songs, list) else []


def load_chart_index(history: dict) -> Dict[str, List[Dict[str, Any]]]:
    """
    {title_key: [{"rank": 1-based rank, "country": cc, "artist": str,
                  "genres": [..]}, ...]} from Apple Music charts, best rank
    first. A title can hold several songs (different artists, same name).
    Cached in music_history.json for 12 h. Never raises.
    """
    index: Dict[str, Dict[str, Any]] = {}

    for cc in CHART_COUNTRIES:
        songs = chart_songs(history, cc)
        for rank, song in enumerate(songs, start=1):
            key = _title_key(song.get("name", ""))
            if key:
                index.setdefault(key, []).append({
                    "rank":    rank,
                    "country": cc,
                    "artist":  song.get("artist", ""),
                    "genres":  song.get("genres") or [],
                    "size":    max(len(songs), 1),
                })

    for hits in index.values():
        hits.sort(key=lambda h: h["rank"])

    print(
        f"  Chart index: {len(index)} songs from "
        f"{', '.join(CHART_COUNTRIES) or 'no countries'}"
    )
    return index


# Every mood has a clip (moods without one use the fallback clip), so mood
# no longer changes which song wins, except devotional songs, kept out as
# before.
_MOOD_SCORE = {
    "sad": 1.0, "love": 1.0, "hype": 1.0, "party": 1.0, "unknown": 1.0,
    "devotional": 0.0,
}


def _score_candidate(
    track: dict,
    key: str,
    rank_0based: int,
    n: int,
    candidate_history: list,
    matured: list,
    chart_index: Optional[dict] = None,
) -> dict:
    """
    Calculate all five scoring signals for one candidate.
    Returns a dict of component scores and the total.
    """
    # A — Instagram Trend Rank (30%)
    rank_score = 1.0 - (rank_0based / max(n - 1, 1))
    A = W_TREND_RANK * rank_score

    # B — Instagram Rank Movement (20%)
    prev_rank = _rank_in_previous_run(key, candidate_history)
    if prev_rank is None or n <= 1:
        movement_score = 0.5   # No prior rank or no rank range to compare.
    else:
        current_rank = rank_0based + 1   # 1-based
        delta        = prev_rank - current_rank   # positive = moved up
        max_delta    = n - 1
        movement_score = max(0.0, min(1.0, (delta + max_delta) / (2 * max_delta)))
    B = W_RANK_MOVEMENT * movement_score

    # C — Instagram Trend Persistence (15%)
    persist = _persistence_score(key, candidate_history, n)
    C = W_TREND_PERSISTENCE * persist

    # D — My-account Performance (25%)
    # How past reels with tag-similar songs performed vs the account average.
    # (The old version used the account-wide average, which was identical for
    # every candidate and so never affected which song won.)
    perf_score = _account_perf_score(track, matured)
    D = W_ACCOUNT_PERF * perf_score

    # E — External Popularity via Last.fm (10%)
    lastfm = track.get("_lastfm")
    if lastfm:
        listeners = lastfm.get("listeners") or 0
        playcount  = lastfm.get("playcount") or 0
        if listeners > 0:
            pop_raw = math.log10(listeners + 1) / math.log10(5_000_000)
        elif playcount > 0:
            pop_raw = math.log10(playcount + 1) / math.log10(500_000_000)
        else:
            pop_raw = 0.0
        E = W_EXTERNAL_POP * min(pop_raw, 1.0)
    else:
        E = 0.0

    # F — On a real chart (Apple Music most-played) = genuinely viral
    chart_s, chart_hit = _chart_score(track, chart_index or {})
    F = W_CHART_MATCH * chart_s

    # G — Mood: neutral for every mood with a clip; devotional scores 0
    mood = _song_mood(track, chart_hit)
    G = W_MOOD_FIT * _MOOD_SCORE[mood]

    return {
        "A":             A,
        "B":             B,
        "C":             C,
        "D":             D,
        "E":             E,
        "F":             F,
        "G":             G,
        "mood":          mood,
        "chart":         (
            f"#{chart_hit['rank']} {chart_hit['country'].upper()}"
            if chart_hit else None
        ),
        "total":         A + B + C + D + E + F + G,
        "rank_score":    rank_score,
        "move_score":    movement_score,
        "persist_score": persist,
        "perf_score":    perf_score,
        "prev_rank":     prev_rank,
    }


# ============================================================
# NODE 0
# SNAPSHOT MATURE REELS (24 h and 72 h, never overwrite)
# ============================================================

def snapshot_mature_reels(state: ReelState) -> ReelState:
    """Freeze at most one observation per Reel in its current age window."""
    print("\n=== SNAPSHOT MATURE REELS ===")

    history = load_history()
    snapped, failed = reel_insights.collect_snapshots(
        history.get("reels", []), fetch=_fetch_insights, utcnow=_utcnow
    )

    if snapped or failed:
        save_history(history)
    print(f"  Snapshotted: {snapped} | Failed: {failed}")
    return state   # ReelState is unchanged — pure side-effect node


# ============================================================
# NODE 1
# SELECT MUSIC  (replaces find_trending_audio)
# ============================================================

def _fetch_meta_catalog(status: Optional[dict] = None) -> list:
    return fetch_meta_catalog(
        graph_get,
        user_id=IG_USER_ID,
        audio_type=AUDIO_TYPE,
        limit=AUDIO_LIMIT,
        max_pages=AUDIO_MAX_PAGES,
        status=status,
    )


def select_music(state: ReelState) -> ReelState:
    """Automatic route: an international chart hit's short original-sound
    clip when one qualifies, otherwise catalog music as before."""
    if INTL_CLIPS_ENABLED and REEL_RENDERER != "v2":
        print("\n[CLIPS] Clip Reels need the V2 renderer — using catalog music.")
    elif INTL_CLIPS_ENABLED:
        try:
            picked = _select_international_clip(state)
        except Exception as exc:
            # The clip search must never stop the daily Reel; catalog music
            # still works. Only the type is logged: messages can hold URLs.
            print(f"  [CLIPS] International clip search failed ({type(exc).__name__}) "
                  "— using catalog music.")
            picked = None
        if picked is not None:
            return picked
    else:
        print("\n[CLIPS] INTL_CLIPS=false — using catalog music.")
    return _select_catalog_music(state)


def _rate_limited(error: Exception) -> bool:
    text = str(error)
    return any(re.search(rf'"code":\s*{code}\b', text) for code in _RATE_LIMIT_CODES)


def _lastfm_for(history: dict, track: dict, title: str, artist: str) -> Optional[dict]:
    """Cached or fresh Last.fm data for one song. Never raises."""
    key = _song_key(track)
    cached = history.get("lastfm_cache", {}).get(key)
    if isinstance(cached, dict):
        try:
            cached_at = datetime.fromisoformat(
                cached["cached_at"].replace("Z", "+00:00")
            ).replace(tzinfo=None)
            if (_utcnow() - cached_at).days <= LASTFM_CACHE_TTL_DAYS:
                return cached
        except (KeyError, AttributeError, TypeError, ValueError):
            pass
    if not LASTFM_API_KEY:
        return None
    data = _enrich_lastfm(title, artist, LASTFM_API_KEY, time.monotonic() + 20)
    if data:
        history.setdefault("lastfm_cache", {})[key] = data
    return data


def _select_international_clip(state: ReelState) -> Optional[ReelState]:
    """
    1. Take Apple Music's top songs for INTL_CHART_COUNTRIES, best rank first,
       without holiday songs or songs already posted.
    2. Search Meta's original sounds for each, a few seconds apart, within a
       search cap and time budget.
    3. Use the first song with a clip that names the song and artist, lasts
       8-30 s and is not a remix, cover, live or other version.
    Returns None when no clip qualifies, so catalog music is used instead.
    """
    print("\n=== SELECT INTERNATIONAL CLIP ===")
    history = load_history()
    used = set(history.get("used_song_keys", []))
    charts = {cc: chart_songs(history, cc) for cc in INTL_CHART_COUNTRIES}
    hits = international_hits(charts, used)
    print(
        "  Charts: "
        + ", ".join(f"{cc.upper()} {len(songs)}" for cc, songs in charts.items())
        + f". {len(hits)} songs left after removing repeats, holiday songs "
        "and songs already posted."
    )

    start, last, searches = time.monotonic(), None, 0
    selected = None
    for hit in hits:
        if searches >= INTL_MAX_SEARCHES:
            print(f"  Stopped after {INTL_MAX_SEARCHES} searches.")
            break
        wait = INTL_SEARCH_GAP_SECONDS - (time.monotonic() - last) if last is not None else 0.0
        elapsed = time.monotonic() - start
        if INTL_TIME_BUDGET_SECONDS - elapsed - max(wait, 0.0) < 1.0:
            print(f"  Stopped at the {INTL_TIME_BUDGET_SECONDS:g}s search budget.")
            break
        if wait > 0:
            time.sleep(wait)
        remaining = INTL_TIME_BUDGET_SECONDS - (time.monotonic() - start)
        last = time.monotonic()
        searches += 1

        name, artist = hit["name"], hit["artist"]

        def _search(path, params, _timeout=min(60.0, max(remaining, 1.0))):
            return graph_get(path, params, timeout=_timeout)

        try:
            clips = fetch_meta_catalog(
                _search,
                user_id=IG_USER_ID,
                audio_type="original_sound",
                limit=AUDIO_LIMIT,
                max_pages=1,
                search_query=clip_search_query(name, artist),
            )
        except (RuntimeError, requests.RequestException) as exc:
            if _rate_limited(exc):
                print("  Meta is limiting requests — stopping the clip search.")
                break
            print(f"  #{hit['rank']} {hit['country'].upper()} '{name}': "
                  f"search failed ({type(exc).__name__})")
            continue
        best, verdicts = pick_clip(clips, name, artist, used)
        if best is None:
            print(f"  #{hit['rank']} {hit['country'].upper()} '{name}' — {artist}: "
                  f"no usable clip ({len(verdicts)} checked)")
            continue
        track = {**best, "title": name, "artist": artist}
        lastfm = _lastfm_for(history, track, name, _primary_artist(artist))
        if is_used_song(track, used, lastfm):
            print(f"  #{hit['rank']} {hit['country'].upper()} '{name}': already posted "
                  "under another listing")
            continue
        quality = next(reason for clip, _, reason in verdicts if clip is best)
        selected = (hit, best, quality, lastfm)
        break

    print(f"  Searched {searches} song(s) in {time.monotonic() - start:.0f}s.")
    if selected is None:
        print("  No international clip qualified.")
        save_history(history)   # keeps the refreshed chart cache
        return None

    hit, clip, quality, lastfm = selected
    audio_id = str(clip.get("audio_id") or clip.get("id"))
    seconds = duration_seconds(clip)
    clip_title = " ".join(str(clip.get("title") or "").split())
    # The chart's song and artist are the song's identity for the caption,
    # mood and repeat checks; the clip title is typed by its uploader.
    track = {
        **clip,
        "title": hit["name"],
        "artist": hit["artist"],
        "audio_type": "original_sound",
        "clip_title": clip_title,
    }
    track["_lastfm"] = lastfm
    track["_meta_rank"] = None
    mood = _song_mood(track, {"genres": hit.get("genres") or []})
    save_history(history)

    reason = (
        f"intl_clip chart={hit['country'].upper()}#{hit['rank']} {quality}"
        f" clip_s={seconds:.1f} mood={mood}"
    )
    print(f"\nSELECTED: '{hit['name']}' by {hit['artist']}")
    print(f"  clip: '{clip_title}' audio_id={audio_id} ({seconds:.1f}s)")
    print(f"  {reason}")

    return {
        **state,
        "audio_id":            audio_id,
        "audio_title":         hit["name"],
        "audio_metadata":      track,
        "audio_duration":      seconds,
        "selected_score":      None,
        "selection_reason":    reason,
        "selection_mode":      "auto",
        "last_candidate_keys": history.get("last_candidate_keys", []),
        "song_mood":           mood,
        "audio_type":          "original_sound",
        "audio_source":        "intl_chart",
        "chart_country":       hit["country"],
        "chart_rank":          hit["rank"],
        "clip_title":          clip_title,
    }


def _select_catalog_music(state: ReelState) -> ReelState:
    """
    1. Fetch ~20 Meta trending candidates.
    2. Enrich each with Last.fm metadata (cached, non-fatal).
    3. Hard-exclude every previously used song.
    4. Score remaining candidates on 5 signals.
    5. Select the top scorer (with small exploration randomness).
    Returns the same state keys as the old find_trending_audio node.
    """
    print("\n=== SELECT MUSIC ===")

    # ── Step A: Fetch Meta candidates (follow paging if offered) ─
    all_tracks = _fetch_meta_catalog()
    result = {"count": len(all_tracks)}

    if not all_tracks:
        raise RuntimeError(
            "Meta returned no Instagram catalog audio.\n"
            f"Raw response: {json.dumps(result, indent=2)}"
        )

    print(f"\nMeta returned {len(all_tracks)} candidate(s).")
    for i, t in enumerate(all_tracks[:60], start=1):
        print(f"  {i:02d}. {t.get('title') or t.get('name')} — {_artist(t)}")

    # ── Step B: Record candidate ranks for this run ───────────
    # (used for rank-movement and persistence scoring in future runs)
    run_at = _utcnow().isoformat() + "Z"
    current_run_candidates = [
        {"key": _song_key(t), "rank": idx + 1}   # 1-based
        for idx, t in enumerate(all_tracks)
    ]

    # ── Step C: Enrich with Last.fm ───────────────────────────
    history = load_history()
    print("\n--- Last.fm Enrichment ---")

    if not LASTFM_API_KEY:
        print("  LASTFM_API_KEY not set — skipping enrichment (non-fatal).")

    lastfm_deadline = time.monotonic() + LASTFM_TIME_BUDGET_SECONDS
    budget_reported = False

    for track in all_tracks:
        key    = _song_key(track)
        title  = track.get("title") or track.get("name") or ""
        artist = _artist(track)

        # Check cache first
        cached = history.get("lastfm_cache", {}).get(key)
        if isinstance(cached, dict):
            try:
                cached_at = datetime.fromisoformat(
                    cached["cached_at"].replace("Z", "+00:00")
                ).replace(tzinfo=None)
                age_days = (_utcnow() - cached_at).days
            except (KeyError, AttributeError, TypeError, ValueError):
                age_days = None      # damaged entry: fetch it again
            if age_days is not None and age_days <= LASTFM_CACHE_TTL_DAYS:
                track["_lastfm"] = cached
                print(
                    f"  [CACHE] '{title}'"
                    f"  listeners={cached.get('listeners')}"
                )
                continue

        # Fetch from Last.fm, within the run's time budget
        if LASTFM_API_KEY and time.monotonic() >= lastfm_deadline:
            if not budget_reported:
                print(
                    f"  [LASTFM] {LASTFM_TIME_BUDGET_SECONDS:g}s budget used — "
                    "remaining songs score without new Last.fm data."
                )
                budget_reported = True
            track["_lastfm"] = None
        elif LASTFM_API_KEY:
            track["_lastfm"] = _enrich_lastfm(title, artist, LASTFM_API_KEY, lastfm_deadline)
            if track["_lastfm"]:
                history.setdefault("lastfm_cache", {})[key] = track["_lastfm"]
                print(
                    f"  [LASTFM] '{title}'"
                    f"  listeners={track['_lastfm'].get('listeners')}"
                    f"  playcount={track['_lastfm'].get('playcount')}"
                    f"  tags={track['_lastfm'].get('tags')}"
                )
            else:
                track["_lastfm"] = None
                print(f"  [LASTFM] '{title}': no match")
        else:
            track["_lastfm"] = None

    # ── Step D: Hard-exclude used songs ──────────────────────
    used_keys = set(history.get("used_song_keys", []))
    fresh     = []

    print("\n--- Used-song Filter ---")
    for track in all_tracks:
        lastfm = track.get("_lastfm")
        key    = _song_key(track, lastfm)
        title  = track.get("title") or track.get("name") or "Unknown"
        artist = _artist(track)

        # Check all three key tiers (meta id, MusicBrainz id, title|artist)
        rejected = is_used_song(track, used_keys, lastfm)

        if rejected:
            print(f"  REJECTED (already used): '{title}' by {artist} [key={key}]")
        else:
            track["_key"] = key
            fresh.append(track)

    if not fresh:
        raise RuntimeError(
            "All Meta candidates have already been used. "
            "No new song available this run. "
            "Wait for Meta to refresh its catalog."
        )

    print(f"  {len(fresh)} candidate(s) remain after exclusions.")

    # ── Step D1: Usable length only ───────────────────────────
    # A track without a usable duration cannot be rendered, so drop it
    # before ranking instead of failing after it wins.
    usable = []
    for track in fresh:
        title = track.get("title") or track.get("name") or "Unknown"
        seconds = duration_seconds(track)
        if seconds is None:
            print(f"  SKIPPED (no usable duration): '{title}'")
        elif seconds > MAX_SONG_SECONDS:
            print(f"  SKIPPED (too long, {seconds / 60:.0f} min): '{title}'")
        else:
            usable.append(track)
    if not usable:
        history.setdefault("candidate_history", []).append({
            "run_at":     run_at,
            "candidates": current_run_candidates,
        })
        history["candidate_history"] = (
            history["candidate_history"][-CANDIDATE_HISTORY_WINDOW:]
        )
        save_history(history)
        raise RuntimeError(
            "No candidate has a usable duration of at most "
            f"{MAX_SONG_SECONDS}s. Cannot build a video without track length."
        )
    fresh = usable

    # ── Step D2: Real songs only ──────────────────────────────
    # Meta's list starts with licensed songs (preview link, no download)
    # and pads the rest with its royalty-free Sound Collection, which
    # nobody searches for. Library tracks are a last resort.
    print("\n--- Real-song Filter ---")
    real = [track for track in fresh if not _is_library_track(track)]
    print(f"  {len(real)} real song(s), {len(fresh) - len(real)} library track(s) dropped.")
    if real:
        fresh = real
    else:
        print("  [WARNING] No real songs left — falling back to library tracks.")

    # ── Step E: Score each remaining candidate ────────────────
    print("\n--- Chart / Mood Fit ---")
    chart_index  = load_chart_index(history)
    matured      = _matured_stats(history.get("reels", []))
    n            = len(all_tracks)
    cand_history = history.get("candidate_history", [])

    print(f"  Matured reels with insights: {len(matured)}")

    for track in fresh:
        key      = track["_key"]
        rank_idx = next(
            (i for i, t in enumerate(all_tracks) if t is track),
            0,
        )
        track["_scores"] = _score_candidate(
            track             = track,
            key               = key,
            rank_0based       = rank_idx,
            n                 = n,
            candidate_history = cand_history,
            matured           = matured,
            chart_index       = chart_index,
        )
        track["_final_score"] = track["_scores"]["total"]
        track["_rank_1based"] = rank_idx + 1

    ranked = sorted(fresh, key=lambda t: t["_final_score"], reverse=True)

    # Log all scores
    print("\n=== CANDIDATE SCORING RESULTS ===")
    for i, t in enumerate(ranked):
        s         = t["_scores"]
        listeners = (t.get("_lastfm") or {}).get("listeners")
        prev_r    = s["prev_rank"]
        move_str  = (
            f"(was #{prev_r})" if prev_r else "(new this run)"
        )
        print(
            f"  #{i+1:02d} '{t.get('title') or t.get('name')}'"
            f" | score={t['_final_score']:.3f}"
            f" | A={s['A']:.3f} B={s['B']:.3f}"
            f" C={s['C']:.3f} D={s['D']:.3f} E={s['E']:.3f}"
            f" F={s['F']:.3f} G={s['G']:.3f}"
            f" | chart={s['chart']} mood={s['mood']}"
            f" | rank=#{t['_rank_1based']} {move_str}"
            f" | tags={(t.get('_lastfm') or {}).get('tags')}"
            f" | listeners={listeners}"
        )

    # ── Step F: Exploration ───────────────────────────────────
    if random.random() < EXPLORATION_RATE and len(ranked) >= 2:
        pool     = ranked[:min(5, len(ranked))]
        selected = random.choice(pool)
        expl_str = f"EXPLORATION (from top-{len(pool)} pool)"
    else:
        selected = ranked[0]
        expl_str = "deterministic (top scorer)"

    sel_title  = selected.get("title") or selected.get("name") or "Unknown"
    sel_artist = _artist(selected)
    sel_s      = selected["_scores"]
    sel_key    = selected["_key"]
    sel_rank   = selected["_rank_1based"]
    listeners  = (selected.get("_lastfm") or {}).get("listeners")

    reason = (
        f"rank=#{sel_rank}"
        f" prev_rank={sel_s['prev_rank']}"
        f" A={sel_s['A']:.3f}"
        f" B={sel_s['B']:.3f}"
        f" C={sel_s['C']:.3f}"
        f" D={sel_s['D']:.3f}"
        f" E={sel_s['E']:.3f}"
        f" F={sel_s['F']:.3f}"
        f" G={sel_s['G']:.3f}"
        f" chart={sel_s['chart']}"
        f" mood={sel_s['mood']}"
        f" listeners={listeners}"
        f" mode={expl_str}"
    )

    print(f"\nSELECTED: '{sel_title}' by {sel_artist}")
    print(f"  key={sel_key}")
    print(f"  score={selected['_final_score']:.3f}")
    print(f"  {reason}")

    # ── Save candidate history for this run ───────────────────
    history.setdefault("candidate_history", []).append({
        "run_at":     run_at,
        "candidates": current_run_candidates,
    })
    history["candidate_history"] = (
        history["candidate_history"][-CANDIDATE_HISTORY_WINDOW:]
    )
    save_history(history)

    # ── Extract audio fields (same contract as old node) ──────
    audio_id = selected.get("id") or selected.get("audio_id")
    if not audio_id:
        raise RuntimeError("Could not find audio ID in selected track.")

    duration = duration_seconds(selected)
    if duration is None:
        raise RuntimeError(
            f"No duration found in selected track: "
            f"{json.dumps({k: v for k, v in selected.items() if not k.startswith('_')}, indent=2)}"
        )

    print(f"  Audio duration: {duration:.2f}s")

    # Tag the selected track with its rank so record_new_reel can store it
    selected["_meta_rank"] = sel_rank

    return {
        **state,
        "audio_id":           str(audio_id),
        "audio_title":        sel_title,
        "audio_metadata":     selected,
        "audio_duration":     duration,
        "selected_score":     selected["_final_score"],
        "selection_reason":   reason,
        "selection_mode":     "auto",
        "last_candidate_keys": [c["key"] for c in current_run_candidates],
        "song_mood":          sel_s["mood"],
        "audio_type":         "music",
        "audio_source":       "music",
    }



# ============================================================
# NODE 1B
# CHOOSE CLIP FOR THE SONG'S MOOD
# ============================================================

def load_clips() -> dict:
    """
    {"fallback": mood, "clips": [clip, ...]} from CLIPS_MANIFEST. Without a
    manifest, the single ASSET_VIDEO clip described by the env settings.
    """
    if CLIPS_MANIFEST.exists():
        with open(CLIPS_MANIFEST, encoding="utf-8") as f:
            return json.load(f)
    return {
        "fallback": "sad",
        "clips": [{
            "name":            "default",
            "mood":            "sad",
            "file":            ASSET_VIDEO,
            "trim_start":      ASSET_TRIM_START,
            "music_start":     MUSIC_START_SECONDS,
            "loop_start":      LOOP_START_SECONDS,
            "thumb_offset_ms": THUMB_OFFSET_MS,
            "framing": {
                "mode":     "split",
                "split_at": SON_SHOT_START,
                "slice_x0": SON_CROP_X0,
                "slice_x1": SON_CROP_X1,
            },
        }],
    }


def choose_clip(state: ReelState) -> ReelState:
    """
    Prefer matching clips, rotating least recently used first. Unknown
    songs rotate across the library until dedicated clips are available.
    """
    print("\n=== CHOOSE CLIP ===")

    manifest = load_clips()
    clips    = manifest.get("clips")
    if not clips:
        raise ValueError("Clip manifest must contain at least one clip.")
    mood = state.get("song_mood")
    if mood not in _MOOD_ORDER:
        mood = "unknown"

    pool = [c for c in clips if c["mood"] == mood]
    if not pool and mood == "unknown":
        pool = [c for c in clips if c["mood"] in _MOOD_ORDER and c["mood"] != "devotional"]
        if not pool:
            raise ValueError("No suitable clips for an unknown song mood.")
        print("  Unknown song mood — rotating available visuals.")
    elif not pool:
        fallback = manifest.get("fallback", "sad")
        pool = [c for c in clips if c["mood"] == fallback] or clips
        print(f"  No clip for mood '{mood}' — using the '{fallback}' clip.")

    last_used = {
        r["clip"]: i
        for i, r in enumerate(load_history().get("reels") or [])
        if r.get("clip")
    }
    clip = min(pool, key=lambda c: last_used.get(c["name"], -1))

    print(f"  Song mood: {mood}")
    print(f"  Clip:      {clip['name']} ({clip['file']})")

    return {
        **state,
        "clip":        clip,
        "asset_video": clip["file"],
    }


# ============================================================
# NODE 2
# GENERATE SHORT TRENDING CAPTION
# ============================================================

# Captions are written to earn saves, shares and comments — the signals
# Reels ranks on — and to be found by people who follow the trend.
# Several variants rotate so consecutive posts never share a caption.
# Hooks follow the clip on screen, so the happy clips never get a
# "he's not winning" caption.
_CAPTION_HOOKS = {
    "unknown": [
        "what's on repeat today? 🎧",
        "one more listen 🎶",
        "headphones on 🎧",
        "today's soundtrack 🎵",
    ],
    "sad": [
        "are ya winning, son? 🎧",
        "dad: are ya winning, son?\nme: 🎧",
        "he's not winning. he's listening to this 🎧",
        "are ya winning, son? (he's not) 🎧",
        "this song at 3am hits different 🎧",
    ],
    "love": [
        "are ya winning, son? 💌",
        "dad: are ya winning, son?\nme, smiling at my phone: 🎧",
        "he's winning. just not at anything dad cares about 💌",
        "are ya winning, son? (in love, apparently) 🎧",
    ],
    "hype": [
        "are ya winning, son? 💪",
        "dad: are ya winning, son?\nme: 😎🎧",
        "he's winning. loudly 💪",
        "are ya winning, son? (dad wasn't ready) 😎",
    ],
    "party": [
        "are ya winning, son? 🪩",
        "dad: are ya winning, son?\nme at 2am: 🪩🎧",
        "he's winning. the neighbours aren't 🪩",
        "are ya winning, son? (the whole house can hear it) 🪩",
    ],
}
_CAPTION_CTAS = [
    "save this for your late night playlist 🔖",
    "send this to someone who needs to hear it 💬",
    "tag the friend who plays this on repeat 👇",
    "rate this song 1-10 in the comments 👇",
    "follow for a new song every day 🎶",
]
# Niche first (less crowded, where the trend lives), then song-discovery.
_HASHTAG_POOL_CORE = ["#areyouwinningson", "#songs"]
_HASHTAG_POOL_ROTATE = [
    "#musicdiscovery", "#latenightvibes", "#songlyrics", "#musicreels",
    "#trendingsongs", "#vibes", "#relatable", "#songoftheday",
]
_MOOD_HASHTAGS = {
    "sad":   ["#sadsongs", "#heartbreak"],
    "love":  ["#lovesongs", "#romantic"],
    "hype":  ["#gymmotivation", "#phonk"],
    "party": ["#partysongs"],
}


def _artist_tag(artist: str) -> Optional[str]:
    first = re.split(r",|&| x | feat\.?| ft\.?", artist or "", flags=re.I)[0]
    tag = re.sub(r"[^0-9a-zA-Z]", "", first)
    return f"#{tag.lower()}" if 3 <= len(tag) <= 25 else None


def generate_caption(state: ReelState):

    print("\n=== GENERATE CAPTION ===")

    audio_title = state.get("audio_title", "")
    meta        = state.get("audio_metadata") or {}
    artist      = _artist(meta)
    mood        = state.get("song_mood") or _song_mood(meta)
    clip_mood   = (state.get("clip") or {}).get("mood", "unknown")

    recent = [
        r.get("caption_hook")
        for r in (load_history().get("reels") or [])[-3:]
    ]
    pool  = _CAPTION_HOOKS.get(clip_mood) or _CAPTION_HOOKS["unknown"]
    hooks = [h for h in pool if h not in recent] or pool
    hook  = state["caption_hook"] if state.get("v2_story") else random.choice(hooks)
    cta   = random.choice(_CAPTION_CTAS)

    clean_title = re.sub(r"[\(\[][^)\]]*[\)\]]", "", audio_title).strip()
    credit = f"🎵 {clean_title}" + (f" — {artist}" if artist else "")

    tags = list(_HASHTAG_POOL_CORE)
    if mood == clip_mood:
        tags += _MOOD_HASHTAGS.get(mood, [])[:1]
    tags += random.sample(_HASHTAG_POOL_ROTATE, 2)
    at = _artist_tag(artist)
    if at:
        tags.append(at)
    tags.extend(["#music", "#playlist"])
    seen: set = set()
    tags = [t for t in tags if not (t in seen or seen.add(t))][:5]

    caption = f"{hook}\n\n{credit}\n{cta}\n\n{' '.join(tags)}"

    print(f"\n  Caption:\n{caption}")

    return {
        **state,
        "caption":      caption,
        "caption_hook": hook,
    }


# ============================================================
# NODE 3
# CALCULATE FINAL VIDEO LENGTH
# ============================================================

# Instagram Reel maximum duration in seconds
# Short on purpose: Reels are ranked heavily on watch-through and replays.
# A 15 s reel people finish (and loop) beats a 90 s one they leave at 10 s,
# especially with a single looping visual.
REEL_MAX_DURATION = float(os.getenv("REEL_MAX_DURATION", "15"))


def calculate_video_duration(state: ReelState):

    print("\n=== CALCULATE VIDEO DURATION ===")

    asset       = state["asset_video"]
    clip        = state["clip"]
    trim        = float(clip.get("trim_start", 0))
    music_start = float(clip["music_start"])

    duration = get_video_duration(asset) - trim
    if duration <= 1:
        raise RuntimeError(
            f"trim_start={trim} leaves only {duration:.2f}s of {asset}."
        )

    audio_duration = state["audio_duration"]

    # Target: asset intro + catalog audio, capped at reel max.
    raw_duration = music_start + audio_duration

    # Instagram Reels max = 90 seconds.
    final_duration = min(raw_duration, REEL_MAX_DURATION)

    print(
        f"Asset duration:       {duration:.3f}s"
    )

    print(
        f"Music starts:         {music_start:.3f}s"
    )

    print(
        f"Catalog audio:        {audio_duration:.3f}s"
    )

    print(
        f"Raw duration:         {raw_duration:.3f}s"
    )

    print(
        f"Final video duration: {final_duration:.3f}s  (capped at {REEL_MAX_DURATION}s for Reels)"
    )

    if duration < music_start:
        raise RuntimeError(
            f"Asset is only {duration:.2f}s long, "
            f"but music starts at {music_start:.2f}s."
        )

    return {
        **state,
        "asset_duration": duration,
        "final_duration": final_duration,
    }


# ============================================================
# NODE 3
# BUILD VIDEO
# ============================================================

def build_video(state: ReelState):

    print("\n=== BUILD VIDEO ===")

    asset = state["asset_video"]
    output = state["output_video"]
    clip = state["clip"]

    final_duration = state["final_duration"]
    asset_duration = state["asset_duration"]
    trim        = float(clip.get("trim_start", 0))
    music_start = float(clip["music_start"])
    loop_start  = float(clip["loop_start"])
    crossfade   = float(clip.get("loop_crossfade", 0))
    audio_boost = float(clip.get("audio_boost", ASSET_AUDIO_BOOST))
    framing     = clip.get("framing") or {"mode": "cover"}

    if loop_start >= asset_duration:
        raise RuntimeError(
            f"loop_start={loop_start} is beyond "
            f"asset duration={asset_duration}"
        )

    if loop_start < music_start:
        raise RuntimeError(
            f"loop_start={loop_start} must be >= "
            f"music_start={music_start}. "
            f"The loop segment must start after the music crossover point."
        )

    temp_dir = Path("reel_tmp")
    temp_dir.mkdir(parents=True, exist_ok=True)

    normalized      = temp_dir / "normalized.mp4"      # video only
    loop_segment    = temp_dir / "loop_segment.mp4"    # video only
    concatenated    = temp_dir / "concatenated.mp4"    # video only
    asset_audio_seg = temp_dir / "asset_audio.aac"
    mixed_audio     = temp_dir / "mixed_audio.aac"

    # Intermediates are encoded near-lossless (CRF 12) so the final encode
    # is the only one that visibly costs quality.
    intermediate_x264 = [
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "12",
        "-pix_fmt", "yuv420p",
    ]

    try:

        # --------------------------------------------------------
        # Normalize video to exact 9:16 portrait, video stream only.
        # Audio is handled separately below, so every file going into the
        # concat has the same single stream.
        #
        # Framing comes from the clip's manifest entry:
        #   "cover": one 9:16 window of the source (center_x / center_y
        #            place it, zoom > 1 crops tighter), full-bleed.
        #   "split": the original sad clip.
        #     0 -> split_at   : dad in the doorway. Centre crop that fills
        #                       the frame (no black bars) frames him well.
        #     split_at -> end : camera pans over the son, laptop and door —
        #                       too wide for a 9:16 crop (it cut off his head
        #                       and the laptop). Show the slice_x0..x1 slice
        #                       full-width over a blurred, darkened copy of
        #                       the frame.
        # --------------------------------------------------------

        cover = (
            f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
            f"crop={WIDTH}:{HEIGHT},setsar=1"
        )
        split_at = float(framing.get("split_at", 0))

        if framing.get("mode") == "split" and 0 < split_at < asset_duration - 0.5:
            x0 = max(0.0, min(float(framing.get("slice_x0", 0.25)), 1.0))
            x1 = max(x0 + 0.1, min(float(framing.get("slice_x1", 0.80)), 1.0))
            filter_complex = (
                f"[0:v]split=2[dadsrc][sonsrc];"
                f"[dadsrc]trim=0:{split_at},setpts=PTS-STARTPTS,{cover}[dad];"
                f"[sonsrc]trim=start={split_at},setpts=PTS-STARTPTS,"
                f"split=2[fgsrc][bgsrc];"
                f"[fgsrc]crop=iw*{x1 - x0:.4f}:ih:iw*{x0:.4f}:0,"
                f"scale={WIDTH}:-2,setsar=1[fg];"
                f"[bgsrc]{cover},gblur=sigma=40,eq=brightness=-0.12[bg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2+{HEIGHT // 20},setsar=1[son];"
                f"[dad][son]concat=n=2:v=1:a=0,fps={FPS}[v]"
            )
        else:
            filter_complex = f"[0:v]{_cover_crop(asset, framing)},fps={FPS}[v]"

        run([
            "ffmpeg", "-y",
            "-ss", f"{trim:.3f}",
            "-i", asset,
            "-filter_complex", filter_complex,
            "-map", "[v]",
            "-an",
            *intermediate_x264,
            str(normalized),
        ])

        # --------------------------------------------------------
        # Extract loop segment
        # --------------------------------------------------------

        loop_duration = asset_duration - loop_start

        run([
            "ffmpeg", "-y",
            "-ss", str(loop_start),
            "-i", str(normalized),
            "-t", str(loop_duration),
            "-an",
            *intermediate_x264,
            str(loop_segment),
        ])

        # --------------------------------------------------------
        # Repeat loop segment to cover final_duration.
        # Built as ONE encoded tail with -stream_loop: concatenating dozens of
        # 0.5 s copies with stream copy dropped a frame per join, so a 30 s
        # reel came out ~1.4 s short.
        # --------------------------------------------------------

        remaining = max(0.0, final_duration - asset_duration)
        concat_files = temp_dir / "concat.txt"

        if remaining > 0:
            tail = temp_dir / "loop_tail.mp4"
            run([
                "ffmpeg", "-y",
                "-stream_loop", "-1",
                "-i", str(loop_segment),
                # +1 s margin (and the crossfade overlap); final -t trims
                "-t", f"{remaining + 1.0 + crossfade:.3f}",
                "-an",
                "-r", str(FPS),
                *intermediate_x264,
                str(tail),
            ])
            parts = [normalized, tail]
        else:
            parts = [normalized]

        if len(parts) == 2 and crossfade > 0:
            # Clips that keep moving to their last frame would jump where
            # the loop starts, so dissolve from the clip's end into it.
            fade_at = max(get_video_duration(str(normalized)) - crossfade, 0.0)
            run([
                "ffmpeg", "-y",
                "-i", str(normalized),
                "-i", str(tail),
                "-filter_complex",
                f"[0:v]settb=AVTB[a];[1:v]settb=AVTB[b];"
                f"[a][b]xfade=transition=fade:duration={crossfade}"
                f":offset={fade_at:.3f},fps={FPS}[v]",
                "-map", "[v]",
                *intermediate_x264,
                str(concatenated),
            ])
        else:
            with open(concat_files, "w", encoding="utf-8") as f:
                for part in parts:
                    f.write(f"file '{part.resolve()}'\n")

            run([
                "ffmpeg", "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", str(concat_files),
                "-c", "copy",
                str(concatenated),
            ])

        # --------------------------------------------------------
        # Build the embedded audio track:
        #   0 -> music_start : original asset audio (boosted by the clip's
        #                      audio_boost, default ASSET_AUDIO_BOOST)
        #   music_start -> end : silence
        #
        # The catalog song is NOT mixed in locally. Instagram plays it via
        # audio_configuration (create_reel_container); video_volume=100 keeps
        # this embedded intro audible on top. So nothing is downloaded here.
        # --------------------------------------------------------

        if _has_audio_stream(asset):
            run([
                "ffmpeg", "-y",
                "-ss", f"{trim:.3f}",
                "-i", asset,
                "-t", str(music_start),
                "-vn",
                "-af", f"volume={audio_boost},aresample=44100",
                "-ac", "2",
                "-acodec", "aac",
                "-b:a", "192k",
                str(asset_audio_seg),
            ])
        else:
            print("Asset has no audio stream — intro will be silent.")
            run([
                "ffmpeg", "-y",
                "-f", "lavfi",
                "-i", "anullsrc=r=44100:cl=stereo",
                "-t", str(music_start),
                "-acodec", "aac",
                "-b:a", "192k",
                str(asset_audio_seg),
            ])

        music_duration = final_duration - music_start

        silence_seg = temp_dir / "silence.aac"
        run([
            "ffmpeg", "-y",
            "-f", "lavfi",
            "-i", "anullsrc=r=44100:cl=stereo",
            "-t", str(music_duration),
            "-acodec", "aac",
            "-b:a", "192k",
            str(silence_seg),
        ])

        audio_concat = temp_dir / "audio_concat.txt"
        with open(audio_concat, "w", encoding="utf-8") as f:
            f.write(f"file '{asset_audio_seg.resolve()}'\n")
            f.write(f"file '{silence_seg.resolve()}'\n")

        run([
            "ffmpeg", "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(audio_concat),
            "-acodec", "aac",
            "-b:a", "192k",
            str(mixed_audio),
        ])

        # --------------------------------------------------------
        # Final encode + mux, trimmed to final_duration.
        # Frames are already 1080x1920 @ FPS, so no scale/crop here.
        # --------------------------------------------------------

        run([
            "ffmpeg", "-y",
            "-i", str(concatenated),
            "-i", str(mixed_audio),
            "-t", str(final_duration),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "libx264",
            "-preset", "medium",
            "-pix_fmt", "yuv420p",
            "-r", str(FPS),
            "-c:a", "aac",
            "-b:a", "192k",
            "-shortest",
            "-movflags", "+faststart",
            output,
        ])

        actual_duration = get_video_duration(output)

        print(
            f"\nFinal MP4:"
            f"\n  {output}"
            f"\n  duration={actual_duration:.3f}s"
        )

    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
        print("\nCleaned up temp directory.")

    return {
        **state,
        "output_video": output,
    }


# ============================================================
# NODE 4
# CHECK PUBLIC VIDEO URL
# ============================================================

# ============================================================
# NODE 4A
# UPLOAD VIDEO TO GOOGLE DRIVE & GET PUBLIC URL
# ============================================================

# The shared Drive file from this run, until cleanup_drive has handled it.
# main() deletes it if a later step fails, so it is never left public.
_pending_drive_file_id: Optional[str] = None


def upload_to_drive(state: ReelState):
    global _pending_drive_file_id

    print("\n=== UPLOAD TO GOOGLE DRIVE ===")

    output = state["output_video"]

    file_id, public_url = DriveClient(_drive_service()).upload_video(output)
    _pending_drive_file_id = file_id

    print(
        f"\nPublic Drive URL:"
        f"\n  {public_url}"
    )

    return {
        **state,
        "video_public_url": public_url,
        "drive_file_id": file_id,
    }


# ============================================================
# NODE 5
# CHECK PUBLIC VIDEO URL
# ============================================================

def check_public_video_url(state: ReelState):

    print("\n=== CHECK VIDEO URL ===")

    # Prefer URL already set by upload_to_drive node.
    # Fall back to VIDEO_PUBLIC_URL env var if Drive upload was skipped.
    url = (
        state.get("video_public_url")
        or VIDEO_PUBLIC_URL
    )

    if not url:
        raise RuntimeError(
            "\nVIDEO_PUBLIC_URL is missing.\n\n"
            "Either set VIDEO_PUBLIC_URL in .env\n"
            "or ensure DRIVE credentials are configured "
            "for auto-upload.\n"
        )

    print(
        "Video URL:"
        f"\n{url}"
    )

    return {
        **state,
        "video_public_url": url,
    }


# ============================================================
# NODE 5
# CREATE INSTAGRAM REEL CONTAINER
# ============================================================

def create_reel_container(state: ReelState):

    print("\n=== CREATE REEL CONTAINER ===")

    params = {
        "media_type": "REELS",
        "video_url": state["video_public_url"],
        # Use dynamically generated caption; fall back to env var CAPTION
        "caption": state.get("caption") or CAPTION,
        "share_to_feed": str(
            SHARE_TO_FEED
        ).lower(),
    }

    thumb_ms = int((state.get("clip") or {}).get("thumb_offset_ms", THUMB_OFFSET_MS))
    final_ms = int(float(state.get("final_duration") or 0) * 1000)
    if thumb_ms > 0 and (not final_ms or thumb_ms < final_ms):
        params["thumb_offset"] = str(thumb_ms)

    # Attach trending audio via audio_configuration.
    # Per Meta Graph API docs, the correct field is audio_configuration
    # which accepts a JSON object with audio_id, audio_volume, video_volume.
    audio_id = state.get("audio_id")

    if audio_id:
        params["audio_configuration"] = json.dumps({
            "audio_id": audio_id,
            "audio_volume": 100,
            "video_volume": 100,  # keep the dad's line audible before the song
        })
        print(
            f"Attaching audio_configuration:"
            f" audio_id={audio_id}"
        )
    else:
        print("WARNING: No audio_id available. Reel will use default audio.")
        if PUBLISH_REEL:
            raise RuntimeError(
                "PUBLISH_REEL=true but no audio_id found. "
                "Cannot publish without trending audio."
            )

    result = graph_post(
        f"/{IG_USER_ID}/media",
        params,
    )

    container_id = result.get("id")

    if not container_id:
        raise RuntimeError(
            "Meta did not return a container ID."
        )

    print(
        f"Container ID: {container_id}"
    )

    return {
        **state,
        "container_id": container_id,
    }


# ============================================================
# NODE 6
# WAIT FOR CONTAINER
# ============================================================

def _sleep_until(deadline: float, seconds: float) -> None:
    """Sleep up to `seconds`, but never past the monotonic deadline."""
    time.sleep(max(0.0, min(seconds, deadline - time.monotonic())))


def wait_for_container(state: ReelState):

    print("\n=== WAIT FOR INSTAGRAM PROCESSING ===")

    container_id = state["container_id"]

    # Up to 90 checks, 10 s apart, within a 15-minute wall-clock limit.
    # A brief network error is retried; only several in a row stop the run.
    # A FINISHED reply that arrives just after the limit is still published:
    # the video is ready and the job has time left (user decision, 2026-12-17).
    max_attempts = 90
    max_wait_seconds = CONTAINER_MAX_WAIT_SECONDS
    max_network_failures = 3

    start_time = time.monotonic()
    network_failures = 0

    for attempt in range(max_attempts):

        if time.monotonic() - start_time >= max_wait_seconds:
            break

        try:
            # Never let one status request run past the wait limit.
            remaining = max_wait_seconds - (time.monotonic() - start_time)
            result = graph_get(
                f"/{container_id}",
                {
                    "fields":
                        "status_code,status"
                },
                timeout=max(1.0, min(60.0, remaining)),
            )
        except requests.RequestException as exc:
            network_failures += 1
            print(
                f"[{attempt + 1}/{max_attempts}] network error "
                f"({network_failures}/{max_network_failures}): {exc}"
            )
            if network_failures >= max_network_failures:
                raise
            _sleep_until(start_time + max_wait_seconds, 10)
            continue
        network_failures = 0

        status_code = result.get(
            "status_code"
        )

        status = result.get(
            "status"
        )

        elapsed = time.monotonic() - start_time

        print(
            f"[{attempt + 1}/{max_attempts}] "
            f"{status_code} - {status} "
            f"(elapsed: {elapsed:.0f}s)"
        )

        if status_code == "FINISHED":

            return {
                **state,
                "status": "FINISHED",
            }

        if status_code in [
            "ERROR",
            "EXPIRED",
        ]:

            raise RuntimeError(
                "Instagram container failed:\n"
                + json.dumps(
                    result,
                    indent=2
                )
            )

        _sleep_until(start_time + max_wait_seconds, 10)

    raise TimeoutError(
        "Instagram container did not finish "
        "within 15 minutes."
    )


# ============================================================
# NODE 7
# PUBLISH
# ============================================================

def publish_reel(state: ReelState):

    print("\n=== PUBLISH REEL ===")

    if not PUBLISH_REEL:

        print(
            "\nPUBLISH_REEL=false"
            "\n"
            "Dry run complete."
            "\n"
            "Nothing was published."
        )

        return {
            **state,
            "status": "DRY_RUN",
        }

    result = graph_post(
        f"/{IG_USER_ID}/media_publish",
        {
            "creation_id":
                state["container_id"],
        },
    )

    media_id = result.get("id")

    if not media_id:
        raise RuntimeError(
            "Instagram did not return media ID."
        )

    print(
        f"\nPublished Instagram Media ID:"
        f" {media_id}"
    )

    return {
        **state,
        "media_id": media_id,
        "published_at": _utcnow().isoformat() + "Z",
        "status": "PUBLISHED",
    }


# ============================================================
# NODE — FIRST COMMENT
# (after publish: a question that invites viewers to reply)
# ============================================================

FIRST_COMMENTS = [
    "rate this song 1–10 👇",
    "be honest… are YOU winning? 👇",
    "who are you sending this to? 👀",
    "song of the day or skip? 👇",
    "drop a song for tomorrow's reel 👇",
    "what were you doing when this came on? 👇",
]


def post_first_comment(state: ReelState) -> ReelState:
    """
    Comment a question on the new reel. Needs instagram_manage_comments
    on the token; without it this logs a warning and the run carries on.
    """
    print("\n=== FIRST COMMENT ===")

    media_id = state.get("media_id")
    if not media_id:
        print("  No media ID (dry run) — skipping.")
        return state

    n_reels = len(load_history().get("reels", []))
    message = FIRST_COMMENTS[n_reels % len(FIRST_COMMENTS)]

    try:
        result = graph_post(f"/{media_id}/comments", {"message": message})
        print(f"  Commented: {message!r} (id {result.get('id')})")
        return {**state, "first_comment": message}
    except Exception as exc:
        print(f"  [WARNING] Could not post first comment: {exc}")
        return state


# ============================================================
# NODE — CLEAN UP DRIVE
# (after publish: Meta has already fetched the video)
# ============================================================

def cleanup_drive(state: ReelState) -> ReelState:
    """
    Delete the uploaded MP4 from Google Drive. By this point the container
    is FINISHED, so Meta has its own copy. Without this, every run leaves a
    publicly shared file behind (6 per day). Non-fatal.
    """
    print("\n=== CLEAN UP DRIVE ===")

    file_id = state.get("drive_file_id")
    if not file_id:
        print("  No Drive file from this run — nothing to delete.")
        return state

    _delete_drive_file(file_id)
    return state


def _delete_drive_file(file_id: str) -> None:
    """Best-effort delete that never raises, so it cannot hide another error."""
    global _pending_drive_file_id
    try:
        DriveClient(_drive_service()).delete_file(file_id)
        print(f"  Deleted Drive file {file_id}")
    except Exception as exc:
        print(f"  [WARNING] Could not delete Drive file {file_id}: {exc}")
    finally:
        if _pending_drive_file_id == file_id:
            _pending_drive_file_id = None


# ============================================================
# NODE — RECORD NEW REEL
# (runs after publish_reel, before END)
# ============================================================

def _uploader_clip(state: dict, meta: dict) -> bool:
    """An original sound with no known song artist (a manual clip ID)."""
    kind = state.get("audio_type") or meta.get("audio_type")
    return kind == "original_sound" and not _artist(meta)


def record_new_reel(state: ReelState) -> ReelState:
    """
    Save the initial history record for the just-published Reel.
    Insights are collected separately near 24 and 72 hours after publication.
    """
    print("\n=== RECORD NEW REEL ===")

    media_id = state.get("media_id")

    if not media_id:
        print("Dry run — PUBLISH_REEL=false. Skipping record.")
        return state

    published_at = state.get("published_at") or _utcnow().isoformat() + "Z"
    audio_meta = state.get("audio_metadata") or {}
    lastfm     = audio_meta.get("_lastfm")
    key        = _song_key(audio_meta, lastfm)

    record: Dict[str, Any] = {
        "song_id":          state.get("audio_id", ""),
        "song_key":         key,
        "title":            state.get("audio_title", ""),
        "artist":           _artist(audio_meta),
        "duration_s":       state.get("audio_duration", 0.0),
        "video_duration_s": state.get("final_duration"),
        "published_at":     published_at,
        "reel_id":          media_id,
        "selection_mode":   state.get("selection_mode", SELECTION_MODE),
        "selected_score":   state.get("selected_score"),
        "selection_reason": state.get("selection_reason", ""),
        "caption_hook":     state.get("caption_hook"),
        "song_mood":        state.get("song_mood"),
        "clip":             (state.get("clip") or {}).get("name"),
        "first_comment":    state.get("first_comment"),
        "meta_rank":        audio_meta.get("_meta_rank"),
        "audio_type":       state.get("audio_type") or audio_meta.get("audio_type") or "music",
        "audio_source":     state.get("audio_source"),
        "chart_country":    state.get("chart_country"),
        "chart_rank":       state.get("chart_rank"),
        "clip_title":       state.get("clip_title"),
        "external_metadata": (
            {k: v for k, v in lastfm.items() if k != "cached_at"}
            if lastfm else None
        ),
        "snapshot_24h":     None,   # filled by snapshot_mature_reels on future run
        "snapshot_72h":     None,
    }
    if isinstance(state.get("v2_story"), dict) and state["v2_story"]:
        record["v2_story"] = state["v2_story"]

    history = load_history()
    history.setdefault("reels", []).append(record)

    # Register all three key tiers so the song can never be selected again
    used = set(history.get("used_song_keys", []))
    if _uploader_clip(state, audio_meta):
        # Uploaders reuse generic titles such as "Original audio"; only the
        # audio ID identifies a manual clip with no song artist.
        clip_id = audio_meta.get("audio_id") or audio_meta.get("id") or state.get("audio_id")
        if clip_id:
            used.add(f"meta:{clip_id}")
    else:
        if key != "text:|":  # an empty title+artist key would block every untitled song
            used.add(key)
        used |= _all_song_keys(audio_meta, lastfm)
    if state.get("audio_source") == "intl_chart":
        # Later charts may spell the song without its credits or co-artists.
        used |= chart_song_keys(str(audio_meta.get("title") or ""),
                                str(audio_meta.get("artist") or ""))
    history["used_song_keys"] = sorted(used)

    # Update last_candidate_keys in history
    history["last_candidate_keys"] = state.get("last_candidate_keys", [])

    save_history(history)

    print(f"  Recorded: reel_id={media_id}")
    print(f"  Mode:     {record['selection_mode']}")
    print(f"  Song:     '{record['title']}' by {record['artist']}")
    print(f"  Clip:     {record['clip']} (song mood: {record['song_mood']})")
    print(f"  Key:      {key}")
    print(f"  Target snapshots: 24 h and 72 h after {published_at}")
    return state


# ============================================================
# NODE 0B
# RESOLVE MANUAL AUDIO  (MANUAL mode only)
# ============================================================

def resolve_manual_audio(state: ReelState) -> ReelState:
    """
    MANUAL mode entry point.
    Accepts either:
      - A numeric Meta audio_id  (e.g. "1234567890123456")
      - A song title             (e.g. "Those Eyes")

    When a title is given, the function fetches Meta's /ig_audio candidate
    list and finds the best matching track — no external APIs needed.
    The matched track provides the real audio_id, duration, download_url, etc.
    """
    print("\n=== RESOLVE MANUAL AUDIO ===")

    raw_input = MANUAL_AUDIO_ID.strip()

    if not raw_input:
        raise RuntimeError(
            "MANUAL mode: no song specified. "
            "Enter either a numeric audio_id or a song title."
        )

    is_numeric = raw_input.isdigit()
    print(f"  Input : '{raw_input}'")
    print(f"  Type  : {'numeric audio_id' if is_numeric else 'song title (searching Meta catalog)'}")

    history   = load_history()
    used_keys = set(history.get("used_song_keys", []))

    # ── BRANCH A: numeric audio_id supplied ─────────────────
    if is_numeric:
        candidate_key = f"meta:{raw_input}"
        if candidate_key in used_keys:
            raise RuntimeError(
                f"MANUAL mode: audio_id '{raw_input}' has already been "
                f"published and is permanently excluded from reuse."
            )

        title    = None
        artist   = None
        duration = None
        metadata: Dict[str, Any] = {"id": raw_input}

        try:
            # Meta's audio lookup refuses requests without user_id.
            result = graph_get(
                f"/{raw_input}",
                {
                    "user_id": IG_USER_ID,
                    "fields": (
                        "id,title,name,artist,display_artist,audio_type,"
                        "duration_in_ms,duration_ms,duration,"
                        "download_url"
                    ),
                },
            )
            metadata = result
            title    = result.get("title") or result.get("name")
            artist   = _artist(result) or None
            duration = duration_seconds(result)
            print(f"  Meta resolved: title='{title}' artist='{artist}' duration={duration}s")
        except Exception as exc:
            print(f"  WARNING: Could not resolve metadata: {exc}")

        if duration is None:
            raise RuntimeError(
                f"MANUAL mode: Meta did not return a duration for "
                f"audio_id '{raw_input}'. Cannot build video without track length."
            )

        track = metadata
        if track.get("audio_type") == "original_sound":
            # A clip's uploader is not the song's artist; keep the clip title
            # and drop the artist fields so the caption and history skip them.
            track = metadata = {k: v for k, v in metadata.items()
                                if k not in ("artist", "display_artist")}
            artist = None
            if REEL_RENDERER != "v2":
                raise RuntimeError(
                    "MANUAL mode: original-sound clips need REEL_RENDERER=v2."
                )
            if duration < CLIP_MIN_SECONDS:
                raise RuntimeError(
                    f"MANUAL mode: clip '{raw_input}' lasts {duration:.1f}s; "
                    f"a Reel needs at least {CLIP_MIN_SECONDS:g}s."
                )
            if duration > CLIP_MAX_SECONDS:
                print(f"  NOTE: clip lasts {duration:.1f}s; the Reel will stop at "
                      f"{CLIP_MAX_SECONDS:g}s.")

        clip_key = f"meta:{track.get('audio_id') or track.get('id') or raw_input}"
        if (clip_key in used_keys if _uploader_clip({}, track)
                else is_used_song(track, used_keys)):
            raise RuntimeError(
                f"MANUAL mode: '{title}' by {artist} has already been "
                f"published (matched by title/artist) and cannot be reused."
            )

    # ── BRANCH B: song title — search Meta catalog ───────────
    else:
        print(f"\n  Fetching Meta /ig_audio catalog to find: '{raw_input}'")

        catalog_status: Dict[str, Any] = {}
        all_tracks = _fetch_meta_catalog(catalog_status)

        if not all_tracks:
            raise RuntimeError(
                "Meta returned no catalog tracks. Cannot search by title."
            )

        print(f"  {len(all_tracks)} tracks in catalog. Matching...")

        query_norm  = _normalise(raw_input)
        best_track  = None
        best_score  = 0.0

        if not query_norm:
            raise RuntimeError(
                f"MANUAL mode: '{raw_input}' has no letters or numbers to search for."
            )

        for t in all_tracks:
            t_title = t.get("title") or t.get("name") or ""
            t_norm  = _normalise(t_title)
            if not t_norm:                     # untitled entries never match
                continue

            if t_norm == query_norm:           # exact match
                best_track = t
                best_score = 1.0
                break

            if query_norm in t_norm or t_norm in query_norm:   # substring
                # Shorter over longer, so the score is 0–1 whichever contains
                # the other ("Love" for "Love Story" scores 0.4, not 2.5).
                score = (
                    min(len(query_norm), len(t_norm))
                    / max(len(query_norm), len(t_norm))
                )
                if score > best_score:
                    best_track = t
                    best_score = score

        if best_score < 1.0 and not catalog_status.get("complete", True):
            # The exact title could be on the page that failed to load.
            raise RuntimeError(
                f"MANUAL mode: no exact match for '{raw_input}' and part of "
                "Meta's catalog failed to load, so a closer match may be missing. "
                "Run the workflow again."
            )

        if best_track is None or best_score < 0.5:
            available = "\n    ".join(
                f"- {t.get('title') or t.get('name') or '(no title)'}"
                f" by {_artist(t) or '(unknown)'}"
                for t in all_tracks
            )
            raise RuntimeError(
                f"'{raw_input}' not found in Meta's current catalog "
                f"({len(all_tracks)} tracks checked).\n\n"
                f"Songs available right now:\n    {available}\n\n"
                f"Check the spelling or try AUTO mode."
            )

        track = best_track
        real_id = str(track.get("audio_id") or track.get("id"))

        print(
            f"  MATCHED: '{track.get('title') or track.get('name')}' "
            f"by {_artist(track)}  "
            f"[audio_id={real_id}  score={best_score:.2f}]"
        )

        if is_used_song(track, used_keys):
            raise RuntimeError(
                f"'{raw_input}' (audio_id={real_id}) has already been "
                f"published and cannot be reused."
            )

        duration = duration_seconds(track)
        if duration is None:
            raise RuntimeError(
                f"Matched track '{raw_input}' has no duration in catalog response."
            )

        title  = track.get("title") or track.get("name")
        artist = _artist(track) or None

    # ── Common output ────────────────────────────────────────
    final_audio_id = str(track.get("audio_id") or track.get("id") or raw_input)
    display_title  = title  or "(unknown title)"
    display_artist = artist or "(unknown artist)"

    print(f"\n  MANUAL SELECTED: '{display_title}' by {display_artist}")
    print(f"  audio_id : {final_audio_id}")
    print(f"  Duration : {duration:.2f}s")

    track["_meta_rank"]      = None
    track["_lastfm"]         = None
    track["_selection_mode"] = "manual"
    audio_type = "original_sound" if track.get("audio_type") == "original_sound" else "music"

    return {
        **state,
        "audio_id":            final_audio_id,
        "audio_title":         display_title,
        "audio_metadata":      track,
        "audio_duration":      duration,
        "selected_score":      None,
        "selection_reason":    f"manual:{raw_input}",
        "selection_mode":      "manual",
        "last_candidate_keys": [],
        "song_mood":           _song_mood(track),
        "audio_type":          audio_type,
        "audio_source":        "manual",
        "clip_title":          display_title if audio_type == "original_sound" else None,
    }


# ============================================================
# LANGGRAPH
# ============================================================


def _route_selection(state: ReelState) -> str:
    """
    Conditional router:
      SELECTION_MODE == "manual" → resolve_manual_audio
      anything else             → select_music  (AUTO)
    """
    if SELECTION_MODE == "manual":
        print("[ROUTER] mode=manual → resolve_manual_audio")
        return "resolve_manual_audio"
    print("[ROUTER] mode=auto → select_music")
    return "select_music"


def prepare_v2(state: ReelState, *, plan_only=False) -> ReelState:
    """Keep story planning and the exact published metadata in one worker."""
    audio_duration = state.get("audio_duration")
    for name, value in (("audio_duration", audio_duration), ("REEL_MAX_DURATION", REEL_MAX_DURATION)):
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{name} must be a positive finite number of seconds")
    if REEL_MAX_DURATION < 8:
        raise ValueError("REEL_MAX_DURATION must allow at least 8 seconds for V2")
    if state.get("audio_type") == "original_sound":
        # A clip is the catchy part itself, so the Reel lasts as long as the
        # clip (rounded down, so the video never outlasts the audio).
        seconds = max(8, min(int(CLIP_MAX_SECONDS), math.floor(audio_duration)))
        print(f"V2 story length {seconds}s to match the {audio_duration:g}s clip.")
    else:
        seconds = max(8, math.floor(min(15, REEL_MAX_DURATION, audio_duration)))
    if audio_duration < 8:
        print(f"WARNING: Track lasts {audio_duration:g}s. Keeping the 8s story, "
              "but Instagram audio may not cover the full video.")
    elif seconds > 8 and state.get("audio_type") != "original_sound":
        print(f"Extending the V2 story to {seconds}s for Instagram music. "
              "Song highlight timing is unverified.")

    worker = Path(__file__).resolve().parent / "v2_moves" / "production.py"
    args = [sys.executable, "-B", str(worker), "--mood", state.get("song_mood") or "unknown",
            "--history", str(MUSIC_HISTORY_PATH.resolve()), "--seconds", str(seconds)]
    if not plan_only:
        args.extend(["--render-to", state["output_video"]])
    result = subprocess.run(args, stdout=subprocess.PIPE, check=True, timeout=1800)
    data = json.loads(result.stdout)
    if not data.get("v2_story") or data.get("final_duration") != seconds:
        raise RuntimeError(f"Invalid V2 story or duration: expected a {seconds}s story")
    return {**state, **data}


def build_graph():

    graph = StateGraph(ReelState)

    # ── Selection nodes (one or the other runs, never both) ──
    graph.add_node("snapshot_mature_reels", snapshot_mature_reels)
    graph.add_node("select_music",          select_music)          # AUTO
    graph.add_node("resolve_manual_audio",  resolve_manual_audio)  # MANUAL
    graph.add_node("record_new_reel",       record_new_reel)
    if REEL_RENDERER == "v2":
        graph.add_node("prepare_v2", prepare_v2)
    elif REEL_RENDERER == "clips":
        graph.add_node("choose_clip", choose_clip)
        graph.add_node("calculate_video_duration", calculate_video_duration)
        graph.add_node("build_video", build_video)
    else:
        raise ValueError("Unknown Reel renderer")

    graph.add_node("generate_caption",        generate_caption)
    graph.add_node("upload_to_drive",         upload_to_drive)
    graph.add_node("check_public_video_url",  check_public_video_url)
    graph.add_node("create_reel_container",   create_reel_container)
    graph.add_node("wait_for_container",      wait_for_container)
    graph.add_node("publish_reel",            publish_reel)
    graph.add_node("post_first_comment",      post_first_comment)
    graph.add_node("cleanup_drive",           cleanup_drive)

    # ── Entry point ───────────────────────────────────────────
    graph.set_entry_point("snapshot_mature_reels")

    # ── Conditional routing: AUTO vs MANUAL ──────────────────
    #    Both paths converge at generate_caption.
    graph.add_conditional_edges(
        "snapshot_mature_reels",
        _route_selection,
        {
            "select_music":         "select_music",
            "resolve_manual_audio": "resolve_manual_audio",
        },
    )

    visual = "prepare_v2" if REEL_RENDERER == "v2" else "choose_clip"
    graph.add_edge("select_music", visual)
    graph.add_edge("resolve_manual_audio", visual)
    graph.add_edge(visual, "generate_caption")
    if REEL_RENDERER == "v2":
        graph.add_edge("generate_caption", "upload_to_drive")
    else:
        graph.add_edge("generate_caption", "calculate_video_duration")
        graph.add_edge("calculate_video_duration", "build_video")
        graph.add_edge("build_video", "upload_to_drive")
    graph.add_edge("upload_to_drive",          "check_public_video_url")
    graph.add_edge("check_public_video_url",   "create_reel_container")
    graph.add_edge("create_reel_container",    "wait_for_container")
    graph.add_edge("wait_for_container",       "publish_reel")
    graph.add_edge("publish_reel",             "post_first_comment")
    graph.add_edge("post_first_comment",       "cleanup_drive")
    graph.add_edge("cleanup_drive",            "record_new_reel")
    graph.add_edge("record_new_reel",          END)

    return graph.compile()


# ============================================================
# MAIN
# ============================================================

def main():

    validate_environment()

    print(
        "\n=========================================="
        "\n AUTOMATED INSTAGRAM REEL BUILDER"
        "\n=========================================="
    )

    print(f"Renderer: {REEL_RENDERER}")
    if REEL_RENDERER == "clips":
        for c in load_clips()["clips"]:
            print(f"  {c['mood']:>6}  {c['name']:<8}  {c['file']}")

    print(
        f"Publishing: "
        f"{PUBLISH_REEL}"
    )

    initial_state: ReelState = {
        "asset_video": ASSET_VIDEO,
        "output_video": OUTPUT_VIDEO,
    }

    app = build_graph()

    try:
        final_state = app.invoke(
            initial_state
        )
    finally:
        # A step after the upload failed, so cleanup_drive never ran.
        if _pending_drive_file_id:
            print("\n=== CLEAN UP DRIVE AFTER FAILURE ===")
            _delete_drive_file(_pending_drive_file_id)

    print(
        "\n=========================================="
        "\n COMPLETE"
        "\n=========================================="
    )

    print(
        json.dumps(
            {
                k: v
                for k, v in final_state.items()
                if k not in [
                    "audio_metadata"
                ]
            },
            indent=2,
            default=str,
        )
    )


if __name__ == "__main__":
    try:
        main()

    except KeyboardInterrupt:

        print(
            "\nStopped by user."
        )

        sys.exit(130)

    except Exception as e:

        import traceback

        print("\nERROR:")
        traceback.print_exc()

        # On GitHub Actions, also emit an annotation so the failure reason
        # shows on the run summary page (and via the checks API) without
        # having to dig through the full log.
        if os.getenv("GITHUB_ACTIONS") == "true":
            msg = f"{type(e).__name__}: {e}"
            msg = (
                msg.replace("%", "%25")
                   .replace("\r", "%0D")
                   .replace("\n", "%0A")
            )[:4000]
            print(f"::error title=Reel builder failed::{msg}")

        sys.exit(1)
