"""Read-only look at Meta's audio for the reel music experiment.

Two modes, both publish nothing and write nothing:

  trending (default)  GET /ig_audio once per audio type ("original_sound" and
                      "music"), printing each item's title, artist, length, ID.
  --international     Takes Apple Music's top songs (US, UK, Canada, Australia
                      by default), searches Meta's original sounds for each one
                      and shows which clip the matching rules would pick, or
                      why every clip was rejected.

Links, tokens and raw responses are never printed. Run it from the
"Check trending audio" workflow, or locally with META_ACCESS_TOKEN and
INSTAGRAM_USER_ID in the project's .env file.
"""

import argparse
import json
import os
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

import requests

from song_selection import (
    _parse_catalog,
    clip_search_query,
    duration_seconds,
    international_hits,
    pick_clip,
)

GRAPH = "https://graph.facebook.com"
AUDIO_TYPES = ("original_sound", "music")
# Meta documents user_id; the publishing code sends ig_user_id. Try both.
USER_PARAMS = ("user_id", "ig_user_id")
LIMIT = 50

CHART_URL = "https://rss.marketingtools.apple.com/api/v2/{cc}/music/most-played/{size}/songs.json"
CHART_SIZE = 100
INTL_COUNTRIES = ("us", "gb", "ca", "au")
HISTORY_PATH = Path(__file__).resolve().parent / "assets" / "music_history.json"
# Graph API throttling codes: stop searching instead of hammering Meta.
RATE_LIMIT_CODES = {4, 17, 32, 613}


def _seconds(item):
    return duration_seconds(item)


def _clean(text, width):
    text = " ".join(str(text or "").split())
    return text[:width]


def describe(item):
    """One log line per item. Never includes URLs."""
    seconds = _seconds(item)
    length = f"{seconds:6.1f}s" if seconds is not None else "     ?s"
    title = _clean(item.get("title"), 50)
    artist = _clean(item.get("display_artist") or item.get("artist"), 30)
    audio_id = _clean(item.get("audio_id") or item.get("id"), 25)
    preview = "preview" if item.get("on_platform_audio_preview_link") else "-"
    download = "download" if item.get("download_url") else "-"
    return f"{length} | {title:<50} | {artist:<30} | {audio_id} | {preview} {download}"


def fetch(audio_type, user_param, user_id, token, version, search_query=None, timeout=60):
    """Return (items, error text). The error text never holds the token."""
    params = {user_param: user_id, "audio_type": audio_type,
              "limit": LIMIT, "access_token": token}
    if search_query:
        params["search_query"] = search_query
    try:
        response = requests.get(f"{GRAPH}/{version}/ig_audio", params=params, timeout=timeout)
    except requests.RequestException as error:
        return None, type(error).__name__
    try:
        payload = response.json()
    except ValueError:
        return None, f"HTTP {response.status_code}, not JSON"
    error = payload.get("error") if isinstance(payload, dict) else None
    if not response.ok or error is not None:
        # Only numeric codes: Meta's message text can echo request values.
        details = error if isinstance(error, dict) else {}
        codes = [f"{name} {details[name]}" for name in ("code", "error_subcode")
                 if isinstance(details.get(name), int) and not isinstance(details.get(name), bool)]
        return None, ", ".join([f"HTTP {response.status_code}", *codes])
    if not isinstance(payload, (dict, list)):
        return None, f"HTTP {response.status_code}, unexpected reply"
    return _parse_catalog(payload), None


def summary(items):
    lengths = sorted(s for s in (_seconds(i) for i in items) if s is not None)
    if not lengths:
        return "no lengths"
    short = sum(1 for s in lengths if s <= 30)
    middle = statistics.median(lengths)
    return (f"{len(items)} items, median {middle:.1f}s, "
            f"shortest {lengths[0]:.1f}s, longest {lengths[-1]:.1f}s, "
            f"{short} of {len(lengths)} are 30s or shorter")


def load_charts(countries, size=CHART_SIZE):
    """Apple's most-played songs per country, in the given country order."""
    charts = {}
    for cc in countries:
        try:
            response = requests.get(CHART_URL.format(cc=cc, size=size), timeout=20)
            response.raise_for_status()
            results = response.json().get("feed", {}).get("results", [])
            charts[cc] = results if isinstance(results, list) else []
        except (requests.RequestException, ValueError, AttributeError) as error:
            print(f"  Chart {cc.upper()}: failed ({type(error).__name__})")
            charts[cc] = []
    return charts


def used_song_keys(path=HISTORY_PATH):
    """Songs already published, read from music history. Never writes it.

    Returns None when the history can't be read, so callers can say so
    instead of treating it as "nothing posted yet".
    """
    try:
        keys = json.loads(Path(path).read_text(encoding="utf-8")).get("used_song_keys")
    except (OSError, ValueError, AttributeError):
        return None
    return set(keys) if isinstance(keys, list) else None


def _reason_group(reason):
    return "wrong length" if reason.startswith("length ") else reason


def _rate_limited(error):
    return any(f"code {code}" == part.strip() for code in RATE_LIMIT_CODES
               for part in error.split(",")) or error.startswith("HTTP 429")


def run_international(token, user_id, version, *, countries=INTL_COUNTRIES,
                      max_searches=30, gap=2.0, budget=180.0,
                      history_path=HISTORY_PATH, sleep=time.sleep, clock=time.monotonic):
    charts = load_charts(countries)
    sizes = ", ".join(f"{cc.upper()} {len(charts[cc])}" for cc in countries)
    used = used_song_keys(history_path)
    print("\n=== International chart hits as original sounds ===")
    if used is None:
        print("  WARNING: music history could not be read, so these picks are NOT "
              "checked against songs already posted.")
        used = set()
    hits = international_hits(charts, used)
    print(f"  Charts: {sizes}. {len(hits)} songs left after removing repeats, "
          "holiday songs and songs already posted.")

    start, last = clock(), None
    searches, picks, rejected, failed = 0, [], Counter(), 0
    stop = None
    for hit in hits:
        if searches >= max_searches:
            stop = f"reached {max_searches} searches"
            break
        wait = gap - (clock() - last) if last is not None else 0.0
        # Stop rather than wait past the budget or start a search without time left.
        if budget - (clock() - start) - max(wait, 0.0) < 1.0:
            stop = f"reached the {budget:g}s time budget"
            break
        if wait > 0:
            sleep(wait)
        remaining = budget - (clock() - start)
        if remaining < 1.0:
            stop = f"reached the {budget:g}s time budget"
            break
        last = clock()
        searches += 1

        name, artist = hit["name"], hit["artist"]
        print(f"\n  #{hit['rank']} {hit['country'].upper()} | {_clean(name, 50)} — {_clean(artist, 40)}")
        items, error = fetch("original_sound", "ig_user_id", user_id, token, version,
                             search_query=clip_search_query(name, artist),
                             timeout=min(60.0, remaining))
        if error:
            failed += 1
            print(f"    search failed ({error})")
            if _rate_limited(error):
                print("\n  Stopped: Meta is limiting requests.")
                break
            continue
        best, verdicts = pick_clip(items, name, artist, used)
        if not verdicts:
            print("    no clips found")
            rejected["no clips found"] += 1
        for clip, quality, reason in verdicts:
            mark = "PICK" if clip is best else ("ok  " if quality is not None else "skip")
            seconds = duration_seconds(clip)
            length = f"{seconds:6.1f}s" if seconds is not None else "     ?s"
            audio_id = _clean(clip.get("audio_id") or clip.get("id"), 25)
            print(f"    {mark} {length} | {_clean(clip.get('title'), 50):<50} | {audio_id} | {reason}")
            if quality is None:
                rejected[_reason_group(reason)] += 1
        if best is not None:
            picks.append((hit, best))

    if stop:
        print(f"\n  Stopped: {stop}.")
    print("\n=== Summary ===")
    print(f"  Searched {searches} songs in {clock() - start:.0f}s "
          f"({failed} searches failed). {len(picks)} had a usable clip.")
    if picks:
        hit, clip = picks[0]
        print(f"  A daily run would use: {_clean(hit['name'], 50)} — {_clean(hit['artist'], 40)}, "
              f"clip {_clean(clip.get('audio_id') or clip.get('id'), 25)} "
              f"({duration_seconds(clip):.1f}s)")
        print("  Listen: https://www.instagram.com/reels/audio/<audio ID>/")
    for reason, count in rejected.most_common():
        print(f"  Clips skipped, {reason}: {count}")
    return 0 if picks else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--international", action="store_true",
                        help="match international chart hits to original-sound clips")
    parser.add_argument("--countries", default=",".join(INTL_COUNTRIES),
                        help="Apple chart countries, best first (default: us,gb,ca,au)")
    parser.add_argument("--max-searches", type=int, default=30)
    args = parser.parse_args([] if argv is None else argv)

    token = os.getenv("META_ACCESS_TOKEN")
    user_id = os.getenv("INSTAGRAM_USER_ID")
    version = os.getenv("META_GRAPH_VERSION", "v24.0")
    if not token or not user_id:
        print("META_ACCESS_TOKEN and INSTAGRAM_USER_ID must be set.")
        return 1

    if args.international:
        countries = tuple(c.strip().lower() for c in args.countries.split(",") if c.strip())
        return run_international(token, user_id, version, countries=countries,
                                 max_searches=max(args.max_searches, 1))

    found_any = False
    for audio_type in AUDIO_TYPES:
        print(f"\n=== Trending {audio_type} ===")
        for user_param in USER_PARAMS:
            items, error = fetch(audio_type, user_param, user_id, token, version)
            if error:
                print(f"  with {user_param}: failed ({error})")
                continue
            found_any = found_any or bool(items)
            print(f"  with {user_param}: {summary(items)}")
            print("  length | title | artist | audio ID | links present")
            for item in items:
                print("  " + describe(item))
            break
    return 0 if found_any else 1


if __name__ == "__main__":
    try:  # Local runs read the project's .env; GitHub passes secrets as env.
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parent / ".env")
    except ImportError:
        pass
    sys.exit(main(sys.argv[1:]))
