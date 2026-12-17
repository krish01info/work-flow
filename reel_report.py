"""Compare Instagram Reels at similar ages using saved insights only."""

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

from reel_insights import snapshot_status, valid_number as _number


V2_METRICS = ("Views", "Reach", "Watch %", "Shares / reach %")
MIN_GROUP_SIZE = 5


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


def _label(value):
    # Prevent saved text from starting a new line or a legacy Actions command.
    return " ".join(value.split()).replace("##[", "# #[") if isinstance(value, str) else ""


def _features(story):
    for key, label in (("premise", "Premise"), ("location", "Location"),
                       ("shot", "Shot"), ("lighting", "Lighting"), ("palette", "Palette")):
        name = _label(story.get(key)).casefold()
        # AI IDs hash the dialogue and do not identify a recurring premise.
        if key == "premise" and re.fullmatch(r"ai_[0-9a-f]{16}", name):
            continue
        if name:
            yield label, name
    lines = story.get("lines")
    if isinstance(lines, list) and lines:
        hook = _label(lines[0]).casefold().replace("'", "").replace("’", "")
        if name := " ".join(re.findall(r"[^\W_]+", hook)):
            yield "Opening hook", name
    for key, label, beats in (("moves", "Opening moves", slice(1)),
                              ("moves", "Later dialogue moves", slice(1, 4)),
                              ("extended_moves", "Extended moves", slice(None))):
        moves = story.get(key)
        if not isinstance(moves, list):
            continue
        # A repeated reaction still represents only one published Reel.
        pairs = moves[beats]
        for pair in sorted({_label(value).casefold() for value in pairs}):
            if re.fullmatch(r"[a-z0-9_]+\|[a-z0-9_]+", pair):
                yield label, pair


def _audio_features(reel):
    """Where the Reel's sound came from and how long the video ran, so
    international clips can be compared with catalog music. Length bands keep
    a longer video's lower watch % from being credited to the sound alone."""
    source = _label(reel.get("audio_source")).casefold()
    yield "Audio source", source or "(unrecorded)"
    seconds = reel.get("video_duration_s")
    if type(seconds) in (int, float) and seconds > 0:
        band = "8-15s" if seconds <= 15 else "16-22s" if seconds <= 22 else "23-30s"
        yield "Video length", band


def _stage(n):
    if n < 10:
        return "Collect data"
    if n < 20:
        return "Preliminary"
    if n < 30:
        return "Compare groups"
    return "Review evidence"


def _v2_report(target, rows, published):
    groups = defaultdict(lambda: defaultdict(list))
    samples = []
    for reel, metrics in rows:
        story = reel.get("v2_story")
        if not isinstance(story, dict) or not story:
            continue
        views, reach, _, _, shares, _, _, _, watch = metrics
        share_rate = 100 * shares / reach if reach and shares is not None else None
        sample = (views, reach, watch, share_rate)
        if all(value is None for value in sample):
            continue
        samples.append(sample)
        for label, name in (*_audio_features(reel), *_features(story)):
            groups[label][name].append(sample)

    n = len(samples)
    yield f"V2 readiness {target}h | N={n} | {_stage(n)}"
    coverage = [f"{key}={sum(row[i] is not None for row in samples)}"
                for i, key in enumerate(V2_METRICS)]
    yield f"V2 published={published} | Usable counts | " + " | ".join(coverage)
    yield (f"Creative selection unchanged. Comparisons require 20 Reels and {MIN_GROUP_SIZE} "
           "readings per metric in each of two groups.")
    for label, grouped in groups.items():
        yield f"{label} | N | " + " | ".join(V2_METRICS)
        eligible = Counter()
        for name, group in sorted(grouped.items()):
            cells = []
            for metric, column in zip(V2_METRICS, zip(*group)):
                values = [v for v in column if v is not None]
                cells.append(f"{median(values):.1f} (n={len(values)})" if values else "-")
                if len(values) >= MIN_GROUP_SIZE:
                    eligible[metric] += 1
            yield f"  • {name} | {len(group)} | " + " | ".join(cells)
        ready = [metric for metric in V2_METRICS if n >= 20 and eligible[metric] >= 2]
        yield f"{label} comparison metrics: " + (", ".join(ready) or "none")


def format_report(reels: list) -> str:
    """Summarize saved results without changing history or querying Meta."""
    lines = [
        "Reel performance | Clip, mood and caption tables show means per Reel, with smaller sample sizes in parentheses.",
        "Engagement % = (likes + comments + shares + saves) / reach × 100.",
        "Watch % = average watch time / video length × 100. Replays can exceed 100%.",
        "A dash means unavailable. Comparison windows are 23–30h and 71–78h.",
        "V2 groups use medians of per-Reel metrics. Shares / reach % = shares / reach × 100.",
    ]
    published = sum(1 for r in reels or [] if isinstance(r, dict)
                    and isinstance(r.get("v2_story"), dict) and r["v2_story"])
    for target in (24, 72):
        rows = []
        counts = Counter()
        for reel in reels or []:
            status = snapshot_status(reel, target)
            counts[status] += 1
            if status == "comparable":
                rows.append((reel, _metrics(reel, reel[f"snapshot_{target}h"])))
        lines.append(
            f"\n{target}h | {len(rows)} comparable, {counts['late']} late, "
            f"{counts['missing']} missing, {counts['invalid']} invalid or early"
        )
        lines.extend(_v2_report(target, rows, published))
        if not rows:
            continue
        for field, label in (("clip", "Clip"), ("song_mood", "Mood"),
                             ("audio_source", "Audio source"),
                             ("caption_hook", "Caption hook")):
            groups = defaultdict(list)
            for reel, metrics in rows:
                groups[_label(reel.get(field)) or "(unrecorded)"].append(metrics)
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
