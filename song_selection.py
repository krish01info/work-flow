"""Shared catalog lookup and track checks for the Reel song selectors."""

import math
from collections.abc import Callable
from typing import Any

import requests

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
    status: dict | None = None,
) -> list[dict]:
    """Fetch catalog pages in rank order, keeping each audio ID once.

    status["complete"] is True only when the last page read reported no
    further page (no cursor, or no paging.next). A failed later page, or
    stopping at the page limit or on a page of repeats while Meta still
    offers paging.next, leaves it False, so manual title search can tell.
    """
    params = {"ig_user_id": user_id, "audio_type": audio_type, "limit": limit}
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
