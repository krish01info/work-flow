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

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request as GoogleRequest
from googleapiclient.discovery import build as gdrive_build
from googleapiclient.http import MediaFileUpload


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
# "manual" — caller supplies an explicit audio_id
SELECTION_MODE  = os.getenv("SELECTION_MODE",  "auto").strip().lower()
MANUAL_AUDIO_ID = os.getenv("MANUAL_AUDIO_ID", "").strip()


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
    clip:                Dict[str, Any]   # manifest entry chosen by choose_clip
    v2_story:            Dict[str, Any]   # only present for a rendered V2 story
    first_comment:       str     # question commented after publish


# ============================================================
# HTTP HELPERS
# ============================================================

GRAPH_BASE = "https://graph.facebook.com"


def graph_get(
    path: str,
    params: Optional[Dict[str, Any]] = None
):
    params = params or {}

    params["access_token"] = META_ACCESS_TOKEN

    url = f"{GRAPH_BASE}/{GRAPH_VERSION}/{path.lstrip('/')}"

    response = requests.get(
        url,
        params=params,
        timeout=60,
    )

    try:
        data = response.json()
    except Exception:
        data = {
            "raw": response.text
        }

    if not response.ok:
        raise RuntimeError(
            f"Meta GET failed ({response.status_code}):\n"
            f"{json.dumps(data, indent=2)}"
        )

    return data


def graph_post(
    path: str,
    data: Optional[Dict[str, Any]] = None
):
    data = data or {}

    data["access_token"] = META_ACCESS_TOKEN

    url = f"{GRAPH_BASE}/{GRAPH_VERSION}/{path.lstrip('/')}"

    response = requests.post(
        url,
        data=data,
        timeout=60,
    )

    try:
        result = response.json()
    except Exception:
        result = {
            "raw": response.text
        }

    if not response.ok:
        raise RuntimeError(
            f"Meta POST failed ({response.status_code}):\n"
            f"{json.dumps(result, indent=2)}"
        )

    return result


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

def _normalise(s: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", s.lower())).strip()


def _song_key(track: dict, lastfm: Optional[dict] = None) -> str:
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


def _artist(track: dict) -> str:
    """Meta's /ig_audio returns the artist as `display_artist`, not `artist`."""
    return (track.get("artist") or track.get("display_artist") or "").strip()


def _text_key(track: dict) -> str:
    title  = _normalise(track.get("title") or track.get("name") or "")
    artist = _normalise(track.get("artist") or "")
    return f"text:{title}|{artist}"


def _all_song_keys(track: dict, lastfm: Optional[dict] = None) -> set:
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


def load_history() -> dict:
    """Load music_history.json; auto-migrates from used_songs.json on first run."""
    if MUSIC_HISTORY_PATH.exists():
        with open(MUSIC_HISTORY_PATH, encoding="utf-8") as f:
            return json.load(f)

    # First run — create empty history.
    history: Dict[str, Any] = {
        "version":           3,
        "used_song_keys":    [],
        "candidate_history": [],
        "lastfm_cache":      {},
        "reels":             [],
    }

    # Migrate legacy used_songs.json if present.
    if _USED_SONGS_LEGACY.exists():
        with open(_USED_SONGS_LEGACY, encoding="utf-8") as f:
            legacy = json.load(f)
        if isinstance(legacy, list):
            for entry in legacy:
                key = f"text:{_normalise(str(entry))}"
                if key not in history["used_song_keys"]:
                    history["used_song_keys"].append(key)
        print(
            f"[MIGRATE] Imported {len(history['used_song_keys'])} entries "
            f"from used_songs.json → music_history.json"
        )

    save_history(history)
    return history


def save_history(history: dict) -> None:
    """Write music_history.json atomically via a temp file."""
    MUSIC_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = MUSIC_HISTORY_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)
    tmp.replace(MUSIC_HISTORY_PATH)


def _snapshot_age_hours(record: dict, now: datetime) -> Optional[float]:
    """Compare timezone-aware timestamps in UTC, treating naive ones as UTC."""
    published = record.get("published_at")
    if not isinstance(published, str):
        return None
    try:
        pub_dt = datetime.fromisoformat(published.replace("Z", "+00:00"))
    except ValueError:
        return None
    if pub_dt.tzinfo is None:
        pub_dt = pub_dt.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return (now - pub_dt).total_seconds() / 3600


def _snapshot_target(record: dict, age_hours: Optional[float]) -> Optional[int]:
    # Daily runs collect insights before publishing, often minutes early.
    # Lifetime counts cannot reconstruct a missed window. Stop after day five.
    if age_hours is None or not 23 <= age_hours < 120 or not record.get("reel_id"):
        return None
    target = 24 if age_hours < 71 else 72
    key = f"snapshot_{target}h"
    if record.get(key) is not None or (record.get(f"{key}_failures") or 0) >= 3:
        return None
    return target


# Meta replaced the Reels "plays" metric with "views". Asking for a metric
# the API version doesn't support fails the *whole* request, so we try the
# batch first and fall back to one metric at a time.
_INSIGHT_METRICS = ["views", "reach", "likes", "comments", "shares", "saved"]
_WATCH_METRICS = ["ig_reels_avg_watch_time", "ig_reels_video_view_total_time"]


def _parse_insights(result: dict) -> Dict[str, Any]:
    # Response: {"data": [{"name": "views", "values": [{"value": N}]}, ...]}
    data: Dict[str, Any] = {}
    raw = result.get("data", [])
    if isinstance(raw, list):
        for item in raw:
            name   = item.get("name") or item.get("id", "")
            values = item.get("values", [])
            if values:
                data[name] = values[-1].get("value")
            elif "value" in item:
                data[name] = item["value"]
    return data


def _fetch_insights(reel_id: str) -> dict:
    """Fetch Reel-level insights from the Meta Insights API."""
    params = {"period": "lifetime"}

    try:
        data = _parse_insights(graph_get(
            f"/{reel_id}/insights",
            {**params, "metric": ",".join(_INSIGHT_METRICS)},
        ))
    except RuntimeError:
        print("  [INSIGHTS] batch request failed, trying per metric")
        data = {}
        for metric in _INSIGHT_METRICS + ["plays"]:
            try:
                data.update(_parse_insights(graph_get(
                    f"/{reel_id}/insights",
                    {**params, "metric": metric},
                )))
            except RuntimeError:
                print(f"  [INSIGHTS] metric '{metric}' not available")

    if not any(data.get(k) is not None for k in _INSIGHT_METRICS + ["plays", "saved_count"]):
        raise RuntimeError(f"No insights metrics returned for reel {reel_id}")

    # Optional metrics are in milliseconds. Never lose core counts when
    # watch metrics are unavailable on an account or API version.
    try:
        data.update(_parse_insights(graph_get(
            f"/{reel_id}/insights", {**params, "metric": ",".join(_WATCH_METRICS)},
        )))
    except RuntimeError:
        for metric in _WATCH_METRICS:
            try:
                data.update(_parse_insights(graph_get(
                    f"/{reel_id}/insights", {**params, "metric": metric},
                )))
            except (RuntimeError, requests.RequestException):
                print(f"  [INSIGHTS] metric '{metric}' not available")
    except requests.RequestException:
        print("  [INSIGHTS] watch time request failed")

    views = data.get("views") if data.get("views") is not None else data.get("plays")
    return {
        "views":    views,
        "plays":    views,          # kept for older history readers
        "reach":    data.get("reach"),
        "likes":    data.get("likes"),
        "comments": data.get("comments"),
        "shares":   data.get("shares"),
        "saved":    data.get("saved") if data.get("saved") is not None else data.get("saved_count"),
        **{metric: data.get(metric) for metric in _WATCH_METRICS},
    }


def _enrich_lastfm(
    title: str,
    artist: str,
    api_key: str,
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

    def _call() -> Optional[dict]:
        try:
            resp = requests.get(
                "https://ws.audioscrobbler.com/2.0/",
                params=params,
                timeout=10,
            )
            if resp.status_code == 429:
                time.sleep(2)
                resp = requests.get(
                    "https://ws.audioscrobbler.com/2.0/",
                    params=params,
                    timeout=10,
                )
            return resp.json()
        except Exception as exc:
            print(f"  [LASTFM] HTTP error for '{title}': {exc}")
            return None

    body = _call()
    if body is None or "error" in body or "track" not in body:
        return None

    t = body["track"]

    playcount = int(t.get("playcount") or 0) or None
    listeners = int(t.get("listeners") or 0) or None
    tags      = [
        tag["name"]
        for tag in t.get("toptags", {}).get("tag", [])[:5]
        if tag.get("name")
    ]
    release_date = (
        (t.get("album") or {}).get("releasedate", "")
    ).strip() or None

    return {
        "cached_at":    datetime.utcnow().isoformat() + "Z",
        "provider":     "lastfm",
        "mbid":         t.get("mbid") or None,
        "playcount":    playcount,
        "listeners":    listeners,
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
    ranks  = []

    for run in window:
        for c in run.get("candidates", []):
            if c["key"] == key:
                ranks.append(c["rank"])   # 1-based
                break

    if not ranks:
        return 0.0

    freq           = len(ranks) / len(window)                      # 0–1
    avg_rank_score = 1.0 - ((sum(ranks) / len(ranks) - 1) / max(n - 1, 1))
    return (freq + avg_rank_score) / 2.0


def _engagement_rate(snapshot: dict) -> float:
    reach = snapshot.get("reach") or 1
    total = (
        (snapshot.get("likes")    or 0)
        + (snapshot.get("comments") or 0)
        + (snapshot.get("shares")   or 0)
        + (snapshot.get("saved")    or 0)
    )
    return total / reach


def _matured_stats(reels: list) -> list:
    """[(engagement_rate, {lowercased Last.fm tags}), ...] for snapshotted reels."""
    stats = []
    for r in reels:
        snap = r.get("snapshot_24h")
        if snap is None:
            continue
        tags = {
            t.lower()
            for t in ((r.get("external_metadata") or {}).get("tags") or [])
        }
        stats.append((_engagement_rate(snap), tags))
    return stats


def _account_perf_score(track: dict, matured: list) -> float:
    """
    0–1 score: how reels with similar songs (sharing a Last.fm tag) have
    performed on this account, relative to the account average.
      0.5 = neutral (no data, no tags, or exactly average)
      1.0 = similar songs got ≥2× the account-average engagement
    Shrunk toward 0.5 when only a few similar reels exist.
    """
    if not matured:
        return 0.5
    account_avg = sum(rate for rate, _ in matured) / len(matured)
    if account_avg <= 0:
        return 0.5

    tags = {
        t.lower()
        for t in ((track.get("_lastfm") or {}).get("tags") or [])
    }
    if not tags:
        return 0.5

    similar = [rate for rate, rtags in matured if rtags & tags]
    if not similar:
        return 0.5

    relative   = (sum(similar) / len(similar)) / account_avg
    raw        = max(0.0, min(1.0, relative / 2.0))
    confidence = min(1.0, len(similar) / 5.0)
    return 0.5 + confidence * (raw - 0.5)


# ============================================================
# TREND FIT — chart match (F) + mood fit (G)
# ============================================================

def _title_key(title: str) -> str:
    """Normalise a song title for cross-source matching: drops
    '(feat. ...)', '[From ...]', ' - Remix' tails and punctuation."""
    t = re.sub(r"[\(\[][^)\]]*[\)\]]", " ", title or "")
    t = re.sub(r"\s+-\s+.*$", " ", t)
    t = re.sub(r"\bfeat\.?.*$|\bft\.?.*$", " ", t, flags=re.I)
    return _normalise(t)


def _is_library_track(track: dict) -> bool:
    """Meta Sound Collection track (royalty-free, downloadable) rather than
    a licensed song: it has a download_url and no in-app preview link."""
    return bool(track.get("download_url")) and not track.get("on_platform_audio_preview_link")


def _artist_names(artist: str) -> set:
    """{'anirudh ravichander', 'deepthi suresh'} from a joined artist string."""
    parts = re.split(r",|&| x | and | feat\.?| ft\.?", artist or "", flags=re.I)
    return {_normalise(p) for p in parts if _normalise(p)}


def _fetch_apple_chart(country: str, size: int) -> list:
    url = (
        "https://rss.marketingtools.apple.com/api/v2/"
        f"{country}/music/most-played/{size}/songs.json"
    )
    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    return resp.json().get("feed", {}).get("results", []) or []


def load_chart_index(history: dict) -> Dict[str, List[Dict[str, Any]]]:
    """
    {title_key: [{"rank": 1-based rank, "country": cc, "artist": str,
                  "genres": [..]}, ...]} from Apple Music charts, best rank
    first. A title can hold several songs (different artists, same name).
    Cached in music_history.json for 12 h. Never raises.
    """
    cache = history.setdefault("chart_cache", {})
    now   = datetime.utcnow()
    index: Dict[str, Dict[str, Any]] = {}

    for cc in CHART_COUNTRIES:
        entry = cache.get(cc) or {}
        fresh = False
        try:
            age = now - datetime.fromisoformat(
                entry["cached_at"].replace("Z", "+00:00")
            ).replace(tzinfo=None)
            fresh = age < timedelta(hours=12)
        except (KeyError, ValueError):
            pass

        if fresh:
            songs = entry.get("songs", [])
        else:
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
                ]
                cache[cc] = {
                    "cached_at": now.isoformat() + "Z",
                    "songs":     songs,
                }
            except Exception as exc:
                print(f"  [CHART] {cc}: fetch failed ({exc}) — using stale cache")
                songs = entry.get("songs", [])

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


def _chart_score(track: dict, chart_index: dict) -> tuple:
    """(0–1 score, match dict or None). #1 on a chart → 1.0, last → ~0.3.
    Title and artist must both match; instrumentals and covers never do."""
    title = track.get("title") or track.get("name") or ""
    if re.search(r"instrumental|karaoke|cover|reels sound", title, re.I):
        return 0.0, None
    key    = _title_key(title)
    names  = _artist_names(_artist(track))
    hit    = next(
        (h for h in (chart_index.get(key) or []) if names & _artist_names(h["artist"])),
        None,
    ) if key else None
    if not hit:
        return 0.0, None
    return 1.0 - 0.7 * (hit["rank"] - 1) / max(hit["size"] - 1, 1), hit


# Song mood picks the clip (see choose_clip). Devotional cues take priority,
# followed by explicit heartbreak cues, metadata and then other title clues.
_MOOD_ORDER = ("devotional", "sad", "love", "hype", "party")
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
# Every mood has a clip (moods without one use the fallback clip), so mood
# no longer changes which song wins, except devotional songs, kept out as
# before.
_MOOD_SCORE = {
    "sad": 1.0, "love": 1.0, "hype": 1.0, "party": 1.0, "unknown": 1.0,
    "devotional": 0.0,
}


def _mood_labels(values) -> set[str]:
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, (list, tuple, set)):
        return set()
    return {v.strip().lower() for v in values if isinstance(v, str)}


def _song_mood(track: dict, chart_hit: Optional[dict] = None) -> str:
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
    for mood in _MOOD_ORDER:
        if tags & _MOOD_TAGS[mood]:
            return mood
    for mood in _MOOD_ORDER:
        if words & _MOOD_WORDS[mood]:
            return mood
    return "unknown"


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
    if prev_rank is None:
        movement_score = 0.5   # new this run — neutral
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
    snapped = failed = 0

    for record in history.get("reels", []):
        age = _snapshot_age_hours(record, datetime.utcnow())
        target = _snapshot_target(record, age)
        if target is None:
            continue

        reel_id = record["reel_id"]
        failures = f"snapshot_{target}h_failures"
        try:
            insights = _fetch_insights(reel_id)
        except Exception as exc:
            failed += 1
            record[failures] = (record.get(failures) or 0) + 1
            print(f"  [WARNING] Snapshot {target}h failed for reel {reel_id}: {type(exc).__name__}")
            continue

        # Recheck after the request in case it crossed a window boundary.
        fetched = datetime.utcnow()
        age = _snapshot_age_hours(record, fetched)
        target = _snapshot_target(record, age)
        if target is None:
            continue
        record[f"snapshot_{target}h"] = {
            **insights,
            "fetched_at": fetched.isoformat() + "Z",
            "age_hours": age,
            "delayed": age > target + 6,
        }
        snapped += 1
        print(f"  [SNAPPED] reel={reel_id} target={target}h age={age:.2f}h views={insights.get('views')}")

    if snapped or failed:
        save_history(history)
    print(f"  Snapshotted: {snapped} | Failed: {failed}")
    return state   # ReelState is unchanged — pure side-effect node


# ============================================================
# NODE 1
# SELECT MUSIC  (replaces find_trending_audio)
# ============================================================

def _parse_catalog(result) -> list:
    raw = None
    if isinstance(result, dict):
        raw = result.get("audio") or result.get("data") or result.get("items")
    elif isinstance(result, list):
        raw = result
    return [
        item for item in (raw or [])
        if isinstance(item, dict) and (item.get("audio_id") or item.get("id"))
    ]


def _fetch_meta_catalog() -> list:
    """Meta /ig_audio candidates, following paging.after for up to
    AUDIO_MAX_PAGES pages. De-duplicated, order preserved (= trend rank)."""
    params: Dict[str, Any] = {
        "ig_user_id": IG_USER_ID,
        "audio_type": AUDIO_TYPE,
        "limit":      AUDIO_LIMIT,
    }
    tracks, seen = [], set()
    for page in range(max(AUDIO_MAX_PAGES, 1)):
        try:
            result = graph_get("/ig_audio", dict(params))
        except RuntimeError:
            if page == 0:
                raise
            print(f"  [CATALOG] page {page + 1} failed — keeping {len(tracks)}")
            break
        batch = _parse_catalog(result)
        new = 0
        for t in batch:
            tid = str(t.get("audio_id") or t.get("id"))
            if tid not in seen:
                seen.add(tid); tracks.append(t); new += 1
        after = (
            ((result.get("paging") or {}).get("cursors") or {}).get("after")
            if isinstance(result, dict) else None
        )
        if not after or not new:
            break
        params["after"] = after
    return tracks


def select_music(state: ReelState) -> ReelState:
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
    run_at = datetime.utcnow().isoformat() + "Z"
    current_run_candidates = [
        {"key": _song_key(t), "rank": idx + 1}   # 1-based
        for idx, t in enumerate(all_tracks)
    ]

    # ── Step C: Enrich with Last.fm ───────────────────────────
    history = load_history()
    print("\n--- Last.fm Enrichment ---")

    if not LASTFM_API_KEY:
        print("  LASTFM_API_KEY not set — skipping enrichment (non-fatal).")

    for track in all_tracks:
        key    = _song_key(track)
        title  = track.get("title") or track.get("name") or ""
        artist = _artist(track)

        # Check cache first
        cached = history.get("lastfm_cache", {}).get(key)
        if cached:
            cached_at  = datetime.fromisoformat(
                cached["cached_at"].replace("Z", "+00:00")
            ).replace(tzinfo=None)
            age_days   = (datetime.utcnow() - cached_at).days
            if age_days <= LASTFM_CACHE_TTL_DAYS:
                track["_lastfm"] = cached
                print(
                    f"  [CACHE] '{title}'"
                    f"  listeners={cached.get('listeners')}"
                )
                continue

        # Fetch from Last.fm
        if LASTFM_API_KEY:
            track["_lastfm"] = _enrich_lastfm(title, artist, LASTFM_API_KEY)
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
        rejected = bool(_all_song_keys(track, lastfm) & used_keys)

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

    # ── Step D2: Real songs only ──────────────────────────────
    # Meta's list starts with licensed songs (preview link, no download)
    # and pads the rest with its royalty-free Sound Collection, which
    # nobody searches for. Library tracks are a last resort.
    print("\n--- Real-song Filter ---")
    real = []
    for track in fresh:
        title  = track.get("title") or track.get("name") or "Unknown"
        dur_ms = track.get("duration_in_ms") or track.get("duration_ms") or 0
        if _is_library_track(track):
            continue
        if dur_ms and dur_ms / 1000 > MAX_SONG_SECONDS:
            print(f"  SKIPPED (too long, {dur_ms / 60000:.0f} min): '{title}'")
            continue
        real.append(track)
    print(f"  {len(real)} real song(s), {len(fresh) - len(real)} library/long track(s) dropped.")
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

    duration_ms = (
        selected.get("duration_in_ms")
        or selected.get("duration_ms")
    )
    duration_s_field = selected.get("duration")

    if duration_ms is not None:
        duration = float(duration_ms) / 1000.0
    elif duration_s_field is not None:
        duration = float(duration_s_field)
    else:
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

def _drive_service():
    """Drive v3 client from the refresh token in the environment."""
    creds = Credentials(
        token=None,
        refresh_token=os.getenv("DRIVE_REFRESH_TOKEN"),
        client_id=os.getenv("GOOGLE_CLIENT_ID"),
        client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/drive.file"],
    )
    creds.refresh(GoogleRequest())
    return gdrive_build(
        "drive",
        "v3",
        credentials=creds,
        cache_discovery=False,
    )


def upload_to_drive(state: ReelState):

    print("\n=== UPLOAD TO GOOGLE DRIVE ===")

    output = state["output_video"]

    service = _drive_service()

    file_metadata = {
        "name": Path(output).name,
    }

    print(f"Uploading {output} to Google Drive...")

    media = MediaFileUpload(
        output,
        mimetype="video/mp4",
        resumable=True,
    )

    uploaded = (
        service.files()
        .create(
            body=file_metadata,
            media_body=media,
            fields="id,name",
        )
        .execute()
    )

    file_id = uploaded.get("id")

    if not file_id:
        raise RuntimeError(
            "Google Drive did not return a file ID."
        )

    print(f"Drive file ID: {file_id}")

    # Make the file publicly readable (anyone with the link)
    service.permissions().create(
        fileId=file_id,
        body={
            "type": "anyone",
            "role": "reader",
        },
    ).execute()

    # Direct download URL. The drive.usercontent host with confirm=t skips
    # the "can't scan for viruses" interstitial that the old
    # drive.google.com/uc link serves for larger files — Meta would fetch
    # that HTML page instead of the MP4 and the container would fail.
    public_url = (
        "https://drive.usercontent.google.com/download"
        f"?id={file_id}&export=download&confirm=t"
    )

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

def wait_for_container(state: ReelState):

    print("\n=== WAIT FOR INSTAGRAM PROCESSING ===")

    container_id = state["container_id"]

    # FIX 4:
    # Increased from 60 -> 90 attempts (15 minutes total).
    # Added elapsed time logging so you can see how long Meta is taking.
    max_attempts = 90

    start_time = time.time()

    for attempt in range(max_attempts):

        result = graph_get(
            f"/{container_id}",
            {
                "fields":
                    "status_code,status"
            },
        )

        status_code = result.get(
            "status_code"
        )

        status = result.get(
            "status"
        )

        elapsed = time.time() - start_time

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

        time.sleep(10)

    raise TimeoutError(
        "Instagram container did not finish "
        "within 15 minutes (90 attempts)."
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
        "published_at": datetime.utcnow().isoformat() + "Z",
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

    try:
        _drive_service().files().delete(fileId=file_id).execute()
        print(f"  Deleted Drive file {file_id}")
    except Exception as exc:
        print(f"  [WARNING] Could not delete Drive file {file_id}: {exc}")

    return state


# ============================================================
# NODE — RECORD NEW REEL
# (runs after publish_reel, before END)
# ============================================================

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

    published_at = state.get("published_at") or datetime.utcnow().isoformat() + "Z"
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
    used.add(key)
    used |= _all_song_keys(audio_meta, lastfm)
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
            result = graph_get(
                f"/{raw_input}",
                {
                    "fields": (
                        "id,title,name,artist,"
                        "duration_in_ms,duration_ms,duration,"
                        "download_url"
                    )
                },
            )
            metadata = result
            title    = result.get("title") or result.get("name")
            artist   = _artist(result) or None
            dur_ms   = result.get("duration_in_ms") or result.get("duration_ms")
            if dur_ms is not None:
                duration = float(dur_ms) / 1000.0
            elif result.get("duration") is not None:
                duration = float(result["duration"])
            print(f"  Meta resolved: title='{title}' artist='{artist}' duration={duration}s")
        except Exception as exc:
            print(f"  WARNING: Could not resolve metadata: {exc}")

        if duration is None:
            raise RuntimeError(
                f"MANUAL mode: Meta did not return a duration for "
                f"audio_id '{raw_input}'. Cannot build video without track length."
            )

        track = metadata

        if _all_song_keys(track) & used_keys:
            raise RuntimeError(
                f"MANUAL mode: '{title}' by {artist} has already been "
                f"published (matched by title/artist) and cannot be reused."
            )

    # ── BRANCH B: song title — search Meta catalog ───────────
    else:
        print(f"\n  Fetching Meta /ig_audio catalog to find: '{raw_input}'")

        all_tracks = _fetch_meta_catalog()

        if not all_tracks:
            raise RuntimeError(
                "Meta returned no catalog tracks. Cannot search by title."
            )

        print(f"  {len(all_tracks)} tracks in catalog. Matching...")

        query_norm  = _normalise(raw_input)
        best_track  = None
        best_score  = 0.0

        for t in all_tracks:
            t_title = t.get("title") or t.get("name") or ""
            t_norm  = _normalise(t_title)

            if t_norm == query_norm:           # exact match
                best_track = t
                best_score = 1.0
                break

            if query_norm in t_norm or t_norm in query_norm:   # substring
                score = len(query_norm) / max(len(t_norm), 1)
                if score > best_score:
                    best_track = t
                    best_score = score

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

        if _all_song_keys(track) & used_keys:
            raise RuntimeError(
                f"'{raw_input}' (audio_id={real_id}) has already been "
                f"published and cannot be reused."
            )

        dur_ms = track.get("duration_in_ms") or track.get("duration_ms")
        if dur_ms is not None:
            duration = float(dur_ms) / 1000.0
        elif track.get("duration") is not None:
            duration = float(track["duration"])
        else:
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
    worker = Path(__file__).resolve().parent / "v2_moves" / "production.py"
    args = [sys.executable, "-B", str(worker), "--mood", state.get("song_mood") or "unknown",
            "--history", str(MUSIC_HISTORY_PATH.resolve())]
    if not plan_only:
        args.extend(["--render-to", state["output_video"]])
    result = subprocess.run(args, stdout=subprocess.PIPE, check=True, timeout=1800)
    data = json.loads(result.stdout)
    duration = data["final_duration"]
    if not data.get("v2_story") or not 0 < duration <= REEL_MAX_DURATION:
        raise RuntimeError("Invalid V2 story or duration")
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

    final_state = app.invoke(
        initial_state
    )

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
