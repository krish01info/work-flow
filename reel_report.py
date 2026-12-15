"""Compare Instagram Reels at similar ages using saved insights only."""

import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean


def _number(value):
    if type(value) in (int, float) and value >= 0 and math.isfinite(value):
        return value
    return None


def _utc(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _age_hours(reel, snapshot):
    age = _number(snapshot.get("age_hours"))
    if age is not None:
        return age
    try:
        elapsed = _utc(snapshot["fetched_at"]) - _utc(reel["published_at"])
        return elapsed.total_seconds() / 3600
    except (KeyError, AttributeError, ValueError, TypeError, OverflowError):
        return None


def _metrics(reel, snapshot):
    keys = ("views", "reach", "likes", "comments", "shares", "saved")
    views, reach, likes, comments, shares, saved = (
        _number(snapshot.get(key)) for key in keys
    )
    actions = (likes, comments, shares, saved)
    engagement = None
    if reach and None not in actions:
        engagement = 100 * sum(actions) / reach
    watch_ms = _number(snapshot.get("ig_reels_avg_watch_time"))
    seconds = watch_ms / 1000 if watch_ms is not None else None
    duration = _number(reel.get("video_duration_s"))
    watched = 100 * seconds / duration if duration and seconds is not None else None
    return views, reach, *actions, engagement, seconds, watched


def _average(column):
    values = [v for v in column if v is not None]
    if not values:
        return "-"
    count = f" ({len(values)})" if len(values) < len(column) else ""
    return f"{mean(values):.1f}{count}"


def format_report(reels: list) -> str:
    """Compute per-Reel means without changing the history or querying Meta."""
    lines = [
        "Reel performance | Means per Reel, with smaller sample sizes in parentheses.",
        "Engagement % = (likes + comments + shares + saves) / reach × 100.",
        "Watch % = average watch time / video length × 100. Replays can exceed 100%.",
        "A dash means unavailable. Comparison windows are 23–30h and 71–78h.",
    ]
    for target in (24, 72):
        rows = []
        late = missing = invalid = 0
        for reel in reels or []:
            if not isinstance(reel, dict):
                invalid += 1
                continue
            snapshot = reel.get(f"snapshot_{target}h")
            if snapshot is None:
                missing += 1
                continue
            if not isinstance(snapshot, dict):
                invalid += 1
                continue
            age = _age_hours(reel, snapshot)
            if snapshot.get("delayed") or (age is not None and age > target + 6):
                late += 1
            elif age is None or age < target - 1:
                invalid += 1
            else:
                metrics = _metrics(reel, snapshot)
                if all(v is None for v in metrics):
                    invalid += 1
                    continue
                rows.append((reel, metrics))
        lines.append(
            f"\n{target}h | {len(rows)} comparable, {late} late, "
            f"{missing} missing, {invalid} invalid or early"
        )
        if not rows:
            continue
        for field, label in (("clip", "Clip"), ("song_mood", "Mood"),
                             ("caption_hook", "Caption hook")):
            groups = defaultdict(list)
            for reel, metrics in rows:
                value = reel.get(field)
                name = " ".join(value.split()) if isinstance(value, str) else ""
                # GitHub Actions also recognizes legacy ##[command] inside lines.
                groups[name.replace("##[", "# #[") or "(unrecorded)"].append(metrics)
            lines.append(
                f"{label} | N | Views | Reach | Likes | Comments | Shares | Saves | "
                "Engagement % | Watch s | Watch %"
            )
            for name, group in sorted(groups.items()):
                values = " | ".join(_average(column) for column in zip(*group))
                lines.append(f"  • {name} | {len(group)} | {values}")
    return "\n".join(lines)


if __name__ == "__main__":
    history_path = Path(__file__).resolve().parent / "assets" / "music_history.json"
    try:
        history = json.loads(history_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Could not read {history_path}: {exc}") from exc
    if not isinstance(history, dict) or not isinstance(history.get("reels"), list):
        raise SystemExit("Expected a reels list in music_history.json.")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(format_report(history["reels"]))
