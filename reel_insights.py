"""Fetch Instagram Reel metrics and update eligible history snapshots."""

from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from math import isfinite
from typing import Any, Dict, Optional

import requests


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


def valid_number(value):
    """Accept finite nonnegative metric values, including real zero counts."""
    if type(value) in (int, float) and value >= 0 and isfinite(value):
        return value
    return None


def snapshot_status(reel, target: int) -> str:
    """Classify a saved reading for comparison, independently of collection retries."""
    if not isinstance(reel, dict):
        return "invalid"
    snapshot = reel.get(f"snapshot_{target}h")
    if snapshot is None:
        return "missing"
    if not isinstance(snapshot, dict):
        return "invalid"
    if snapshot.get("delayed"):
        return "late"
    age = valid_number(snapshot.get("age_hours"))
    if age is None:
        try:
            fetched = datetime.fromisoformat(snapshot["fetched_at"].replace("Z", "+00:00"))
            age = _snapshot_age_hours(reel, fetched)
        except (KeyError, AttributeError, ValueError, TypeError, OverflowError):
            return "invalid"
    if age is None or age < target - 1:
        return "invalid"
    if age > target + 6:
        return "late"
    for key in (*_INSIGHT_METRICS, "ig_reels_avg_watch_time"):
        if valid_number(snapshot.get(key)) is not None:
            return "comparable"
    return "invalid"


def _parse_insights(result: dict) -> Dict[str, Any]:
    # Response: {"data": [{"name": "views", "values": [{"value": N}]}, ...]}
    # Skip entries with an unexpected shape instead of failing the snapshot.
    data: Dict[str, Any] = {}
    raw = result.get("data", []) if isinstance(result, dict) else None
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("id")
            if not isinstance(name, str) or not name:
                continue
            values = item.get("values")
            if isinstance(values, list) and values:
                last = values[-1]
                if isinstance(last, dict) and "value" in last:
                    data[name] = last["value"]
            elif "value" in item:
                data[name] = item["value"]
    return data


def fetch_insights(reel_id: str, *, graph_get: Callable[[str, dict[str, str]], dict]) -> dict:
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


def collect_snapshots(
    records: Iterable[dict],
    *,
    fetch: Callable[[str], dict],
    utcnow: Callable[[], datetime],
) -> tuple[int, int]:
    """Update records in place and count new snapshots and failed fetches."""
    snapped = failed = 0

    for record in records:
        age = _snapshot_age_hours(record, utcnow())
        target = _snapshot_target(record, age)
        if target is None:
            continue

        reel_id = record["reel_id"]
        failures = f"snapshot_{target}h_failures"
        try:
            insights = fetch(reel_id)
        except Exception as exc:
            failed += 1
            record[failures] = (record.get(failures) or 0) + 1
            print(f"  [WARNING] Snapshot {target}h failed for reel {reel_id}: {type(exc).__name__}")
            continue

        # Recheck after the request in case it crossed a window boundary.
        fetched = utcnow()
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

    return snapped, failed
