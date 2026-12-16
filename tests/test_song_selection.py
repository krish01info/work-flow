from unittest.mock import Mock, call

import pytest
import requests

import reelbuilder as rb


@pytest.fixture
def selection(monkeypatch):
    history = {}
    graph_get = Mock()
    save_history = Mock()
    monkeypatch.setattr(
        requests.sessions.Session, "request",
        Mock(side_effect=AssertionError("Unexpected live HTTP request")),
    )
    monkeypatch.setattr(rb, "graph_get", graph_get)
    monkeypatch.setattr(rb, "load_history", lambda: history)
    monkeypatch.setattr(rb, "save_history", save_history)
    monkeypatch.setattr(rb, "load_chart_index", lambda _: {})
    monkeypatch.setattr(rb, "LASTFM_API_KEY", "")
    monkeypatch.setattr(rb, "IG_USER_ID", "test-user")
    monkeypatch.setattr(rb, "AUDIO_TYPE", "music")
    monkeypatch.setattr(rb, "AUDIO_LIMIT", 10)
    monkeypatch.setattr(rb, "AUDIO_MAX_PAGES", 4)
    monkeypatch.setattr(rb, "MAX_SONG_SECONDS", 480)
    monkeypatch.setattr(rb, "EXPLORATION_RATE", 0.1)
    monkeypatch.setattr(rb.random, "random", lambda: 0.9)
    return history, graph_get, save_history


def track(audio_id, title, **fields):
    return {"audio_id": audio_id, "title": title, "artist": "Artist", "duration_ms": 9000, **fields}


@pytest.mark.parametrize("previous_rank", [1, 3])
def test_single_returning_candidate_has_neutral_rank_movement(selection, previous_rank):
    history, graph_get, save_history = selection
    history["candidate_history"] = [
        {"candidates": [{"key": "meta:101", "rank": previous_rank}]}
    ]
    graph_get.return_value = [track("101", "Night Shift")]

    result = rb.select_music({})

    assert result["audio_id"] == "101"
    scores = result["audio_metadata"]["_scores"]
    assert scores["prev_rank"] == previous_rank
    assert scores["move_score"] == 0.5
    assert history["candidate_history"][-1]["candidates"] == [{"key": "meta:101", "rank": 1}]
    save_history.assert_called_once_with(history)


def test_auto_preserves_catalog_rank_and_publishes_id_first(selection, monkeypatch):
    history, graph_get, save_history = selection
    history["used_song_keys"] = ["meta:101", "text:used title|artist", "mbid:used-recording"]
    monkeypatch.setattr(rb, "W_TREND_RANK", 0.15)
    monkeypatch.setattr(rb, "W_EXTERNAL_POP", 0)
    monkeypatch.setattr(rb, "LASTFM_API_KEY", "test-only")
    monkeypatch.setattr(
        rb, "_enrich_lastfm",
        lambda title, *_: {"mbid": "used-recording"} if title == "Same Recording" else None,
    )
    winner = track("104", "Night Shift", id="901", duration_in_ms=12500)
    graph_get.side_effect = [
        {
            "audio": [
                track("101", "Used ID"),
                track("102", "Used Title"),
                track("103", "Same Recording"),
                winner,
            ],
            "paging": {"cursors": {"after": "page-two"}},
        },
        {"items": [track("104", "Repeated Entry"), track("105", "Another Track")]},
    ]

    result = rb.select_music({"mode_marker": "unchanged"})

    assert result["audio_id"] == "901"
    assert result["audio_title"] == "Night Shift"
    assert result["audio_duration"] == 12.5
    assert result["audio_metadata"]["_meta_rank"] == 4
    assert result["selection_mode"] == "auto"
    assert result["mode_marker"] == "unchanged"
    assert result["last_candidate_keys"] == [f"meta:{key}" for key in range(101, 106)]
    assert [(item["key"], item["rank"]) for item in history["candidate_history"][-1]["candidates"]] == [
        (f"meta:{key}", rank) for rank, key in enumerate(range(101, 106), 1)
    ]
    params = {"ig_user_id": "test-user", "audio_type": "music", "limit": 10}
    assert graph_get.call_args_list == [
        call("/ig_audio", params),
        call("/ig_audio", {**params, "after": "page-two"}),
    ]
    save_history.assert_called_once_with(history)


def test_auto_keeps_catalog_items_when_a_later_page_fails(selection):
    history, graph_get, save_history = selection
    graph_get.side_effect = [
        {"data": [track("101", "Night Shift")], "paging": {"cursors": {"after": "next"}}},
        RuntimeError("catalog unavailable"),
    ]

    result = rb.select_music({})

    assert result["audio_id"] == "101"
    assert result["last_candidate_keys"] == ["meta:101"]
    assert graph_get.call_count == 2
    save_history.assert_called_once_with(history)


def test_auto_propagates_first_page_error_and_does_not_save(selection):
    history, graph_get, save_history = selection
    error = RuntimeError("catalog unavailable")
    graph_get.side_effect = error

    with pytest.raises(RuntimeError) as raised:
        rb.select_music({})

    assert raised.value is error
    assert history == {}
    save_history.assert_not_called()


def test_auto_still_saves_candidate_history_before_rejecting_missing_duration(selection):
    history, graph_get, save_history = selection
    graph_get.return_value = [{"audio_id": "101", "title": "Night Shift"}]

    with pytest.raises(RuntimeError, match="No duration found in selected track"):
        rb.select_music({})

    assert history["candidate_history"][-1]["candidates"] == [{"key": "meta:101", "rank": 1}]
    save_history.assert_called_once_with(history)


def test_manual_exact_title_beats_partial_and_uses_audio_id_first(selection, monkeypatch):
    _, graph_get, save_history = selection
    monkeypatch.setattr(rb, "MANUAL_AUDIO_ID", "  NIGHT SHIFT! ")
    graph_get.return_value = [
        track("101", "Night Shift Remix"),
        {"id": "902", "audio_id": "102", "name": "Night Shift", "duration": "11.25"},
        track("103", "Night Shift"),
    ]

    result = rb.resolve_manual_audio({})

    assert result["audio_id"] == "102"
    assert result["audio_title"] == "Night Shift"
    assert result["audio_duration"] == 11.25
    assert result["last_candidate_keys"] == []
    save_history.assert_not_called()


def test_manual_duplicate_title_match_does_not_select_the_next_match(selection, monkeypatch):
    history, graph_get, _ = selection
    history["used_song_keys"] = ["meta:101"]
    monkeypatch.setattr(rb, "MANUAL_AUDIO_ID", "Night Shift")
    graph_get.return_value = [track("101", "Night Shift"), track("102", "Night Shift")]

    with pytest.raises(RuntimeError, match="audio_id=101.*already been published"):
        rb.resolve_manual_audio({})


def test_manual_numeric_id_checks_history_before_fetching(selection, monkeypatch):
    history, graph_get, _ = selection
    history["used_song_keys"] = ["meta:101"]
    monkeypatch.setattr(rb, "MANUAL_AUDIO_ID", "101")

    with pytest.raises(RuntimeError, match="audio_id '101' has already been published"):
        rb.resolve_manual_audio({})

    graph_get.assert_not_called()


def test_manual_numeric_id_uses_resolved_audio_id_and_duration(selection, monkeypatch):
    _, graph_get, _ = selection
    monkeypatch.setattr(rb, "MANUAL_AUDIO_ID", "101")
    graph_get.return_value = track("102", "Night Shift", id="101", duration_ms=0, duration=20)

    result = rb.resolve_manual_audio({})

    assert result["audio_id"] == "102"
    assert result["audio_duration"] == 0.0
    assert graph_get.call_args.args[0] == "/101"


def test_manual_numeric_id_rejects_resolved_title_and_artist_duplicate(selection, monkeypatch):
    history, graph_get, _ = selection
    history["used_song_keys"] = ["text:night shift|artist"]
    monkeypatch.setattr(rb, "MANUAL_AUDIO_ID", "101")
    graph_get.return_value = track("102", "Night Shift", id="101")

    with pytest.raises(RuntimeError, match="matched by title/artist"):
        rb.resolve_manual_audio({})
