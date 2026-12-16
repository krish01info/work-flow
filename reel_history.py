"""JSON storage and first-run migration for the publisher's reel history."""

import json
from pathlib import Path

from song_metadata import normalize_text


def load_history(history_path: Path, legacy_path: Path) -> dict:
    """Read saved history or initialize it from the old song list."""
    if history_path.exists():
        with history_path.open(encoding="utf-8") as file:
            return json.load(file)

    history = {
        "version": 3,
        "used_song_keys": [],
        "candidate_history": [],
        "lastfm_cache": {},
        "reels": [],
    }

    if legacy_path.exists():
        with legacy_path.open(encoding="utf-8") as file:
            legacy = json.load(file)
        if isinstance(legacy, list):
            for entry in legacy:
                key = f"text:{normalize_text(str(entry))}"
                if key not in history["used_song_keys"]:
                    history["used_song_keys"].append(key)
        print(
            f"[MIGRATE] Imported {len(history['used_song_keys'])} entries "
            "from used_songs.json → music_history.json"
        )

    save_history(history_path, history)
    return history


def save_history(history_path: Path, history: dict) -> None:
    """Write history atomically by replacing it with the completed file."""
    history_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = history_path.with_suffix(".tmp")
    with temporary_path.open("w", encoding="utf-8") as file:
        json.dump(history, file, indent=2, ensure_ascii=False)
    temporary_path.replace(history_path)
