import json
from pathlib import Path

import pytest

import reelbuilder as rb


@pytest.fixture
def history_files(tmp_path, monkeypatch):
    current_path = tmp_path / "assets" / "music_history.json"
    legacy_path = tmp_path / "used_songs.json"
    monkeypatch.setattr(rb, "MUSIC_HISTORY_PATH", current_path)
    monkeypatch.setattr(rb, "_USED_SONGS_LEGACY", legacy_path)
    return current_path, legacy_path


def test_existing_history_is_loaded_without_rewriting_it(history_files):
    current_path, legacy_path = history_files
    current_path.parent.mkdir()
    original = '{"reels":[{"title":"Café"}],"additional_data":{"keep":true}}'
    current_path.write_text(original, encoding="utf-8")
    legacy_path.write_text('["ignored"]', encoding="utf-8")

    assert rb.load_history() == json.loads(original)
    assert current_path.read_text(encoding="utf-8") == original


def test_first_run_creates_history_with_existing_defaults(history_files):
    current_path, _ = history_files
    expected = {
        "version": 3,
        "used_song_keys": [],
        "candidate_history": [],
        "lastfm_cache": {},
        "reels": [],
    }

    assert rb.load_history() == expected
    assert current_path.read_text(encoding="utf-8") == json.dumps(expected, indent=2)
    assert not current_path.with_suffix(".tmp").exists()


@pytest.mark.parametrize(
    ("legacy", "keys"),
    [
        (["  CAFÉ! ", "café", "Night  Shift", 42], ["text:café", "text:night shift", "text:42"]),
        ({"songs": ["ignored"]}, []),
    ],
)
def test_first_run_migrates_legacy_song_keys(history_files, legacy, keys):
    current_path, legacy_path = history_files
    original = json.dumps(legacy, ensure_ascii=False)
    legacy_path.write_text(original, encoding="utf-8")

    migrated = rb.load_history()

    assert migrated["used_song_keys"] == keys
    assert current_path.read_text(encoding="utf-8") == json.dumps(migrated, indent=2, ensure_ascii=False)
    assert legacy_path.read_text(encoding="utf-8") == original


def test_failed_replacement_preserves_previous_history(history_files, monkeypatch):
    current_path, _ = history_files
    previous = {"reels": [{"reel_id": "previous"}]}
    replacement = {"reels": [{"reel_id": "new"}]}
    rb.save_history(previous)
    original = current_path.read_bytes()

    def reject_replacement(source, destination):
        assert source == current_path.with_suffix(".tmp")
        assert destination == current_path
        assert json.loads(source.read_text(encoding="utf-8")) == replacement
        assert current_path.read_bytes() == original
        raise PermissionError("history file is locked")

    monkeypatch.setattr(Path, "replace", reject_replacement)
    with pytest.raises(PermissionError, match="history file is locked"):
        rb.save_history(replacement)

    assert current_path.read_bytes() == original
