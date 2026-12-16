"""Shared catalog lookup and track checks for the Reel song selectors."""

from collections.abc import Callable
from typing import Any

from song_metadata import all_song_keys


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
) -> list[dict]:
    """Fetch catalog pages in rank order, keeping each audio ID once."""
    params = {"ig_user_id": user_id, "audio_type": audio_type, "limit": limit}
    tracks, seen = [], set()
    for page in range(max(max_pages, 1)):
        try:
            result = graph_get("/ig_audio", dict(params))
        except RuntimeError:
            if page == 0:
                raise
            print(f"  [CATALOG] page {page + 1} failed — keeping {len(tracks)}")
            break

        new = 0
        for track in _parse_catalog(result):
            audio_id = str(track.get("audio_id") or track.get("id"))
            if audio_id not in seen:
                seen.add(audio_id)
                tracks.append(track)
                new += 1
        after = (
            ((result.get("paging") or {}).get("cursors") or {}).get("after")
            if isinstance(result, dict) else None
        )
        if not after or not new:
            break
        params["after"] = after
    return tracks


def duration_seconds(track: dict) -> float | None:
    """Read the catalog duration, preferring the existing millisecond fields."""
    duration_ms = track.get("duration_in_ms") or track.get("duration_ms")
    if duration_ms is not None:
        return float(duration_ms) / 1000.0
    seconds = track.get("duration")
    if seconds is not None:
        return float(seconds)
    return None


def is_used_song(track: dict, used_keys: set[str], lastfm: dict | None = None) -> bool:
    """Check all available identity keys against previously published songs."""
    return bool(all_song_keys(track, lastfm) & used_keys)
