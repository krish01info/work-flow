from unittest.mock import patch

import reelbuilder as rb


def test_record_preserves_publish_time_and_rendered_length():
    previous = {"reel_id": "old", "snapshot_24h": {"views": 42}}
    history = {"reels": [previous]}
    state = {
        "media_id": "new",
        "published_at": "2026-11-08T13:19:00Z",
        "audio_duration": 180,
        "final_duration": 12.5,
        "clip": {"name": "love_a"},
        "song_mood": "love",
        "caption_hook": "Headphones on",
    }
    with patch.object(rb, "load_history", return_value=history), \
            patch.object(rb, "save_history") as save:
        rb.record_new_reel(state)
    save.assert_called_once_with(history)
    old, recorded = history["reels"]
    assert old == {"reel_id": "old", "snapshot_24h": {"views": 42}}
    assert recorded["published_at"] == state["published_at"]
    assert recorded["duration_s"] == 180
    assert recorded["video_duration_s"] == 12.5
    assert recorded["snapshot_24h"] is recorded["snapshot_72h"] is None
    assert recorded["clip"] == "love_a"
    assert recorded["song_mood"] == "love"
    assert recorded["caption_hook"] == "Headphones on"
    assert "v2_story" not in recorded


def test_published_v2_metadata_is_saved_only_with_media_id():
    history = {"reels": []}
    metadata = {"story_id": "party/dad_knows_the_intro/0-1", "palette": "jade"}
    with patch.object(rb, "load_history", return_value=history), \
            patch.object(rb, "save_history") as save:
        rb.record_new_reel({"v2_story": metadata})
        save.assert_not_called()
        rb.record_new_reel({"media_id": "published", "v2_story": metadata})
    save.assert_called_once_with(history)
    assert history["reels"][0]["v2_story"] == metadata


def test_dry_run_does_not_record_a_reel():
    with patch.object(rb, "save_history") as save:
        rb.record_new_reel({"status": "DRY_RUN"})
    save.assert_not_called()
