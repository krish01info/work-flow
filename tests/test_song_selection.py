from unittest.mock import Mock, call

import pytest
import requests

import reelbuilder as rb
import reel_insights


@pytest.mark.parametrize("age,expected", [
    (22.99, "invalid"), (23, "comparable"), (30, "comparable"), (30.01, "late"),
])
def test_snapshot_status_windows(age, expected):
    for target in (24, 72):
        snap = {"age_hours": age + target - 24, "views": 0}
        assert reel_insights.snapshot_status({f"snapshot_{target}h": snap}, target) == expected


def test_snapshot_status_legacy_and_invalid_readings():
    status = reel_insights.snapshot_status
    assert status({}, 24) == "missing"
    assert status(None, 24) == "invalid"
    assert status({"snapshot_24h": {"age_hours": 24, "views": False}}, 24) == "invalid"
    snap = {"fetched_at": "2026-12-16T12:00:00Z", "ig_reels_avg_watch_time": 1000}
    reel = {"published_at": "2026-12-15T17:30:00+05:30", "snapshot_24h": snap}
    assert status(reel, 24) == "comparable"
    snap["delayed"] = True
    assert status(reel, 24) == "late"


def test_song_performance_requires_five_complete_matching_readings():
    def record(tag, **changes):
        snap = dict(age_hours=24, reach=100, likes=10, comments=0, shares=0, saved=0)
        return {"external_metadata": {"tags": [tag]}, "snapshot_24h": {**snap, **changes}}

    candidate = {"_lastfm": {"tags": ["pop"]}}
    reels = [record("POP") for _ in range(4)] + [record("rock", likes=0)]
    reels.extend(record("pop", **changes) for changes in [
        {"age_hours": 31}, {"delayed": True}, {"age_hours": 22}, {"reach": 0},
        {"reach": None}, {"likes": -1}, {"comments": False}, {"shares": float("nan")},
        {"saved": None}, {"likes": float("inf")},
    ])
    stats = rb._matured_stats(reels)
    assert len(stats) == 5
    assert rb._account_perf_score(candidate, stats) == 0.5
    reels.append(record(" pop "))
    stats = rb._matured_stats(reels)
    assert rb._account_perf_score(candidate, stats) == pytest.approx(0.6)
    assert rb._account_perf_score({}, stats) == 0.5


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

    with pytest.raises(RuntimeError, match="No candidate has a usable duration"):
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
    # A zero millisecond field is unusable, so the seconds field is used.
    assert result["audio_duration"] == 20.0
    assert graph_get.call_args.args[0] == "/101"


def test_manual_numeric_id_rejects_resolved_title_and_artist_duplicate(selection, monkeypatch):
    history, graph_get, _ = selection
    history["used_song_keys"] = ["text:night shift|artist"]
    monkeypatch.setattr(rb, "MANUAL_AUDIO_ID", "101")
    graph_get.return_value = track("102", "Night Shift", id="101")

    with pytest.raises(RuntimeError, match="matched by title/artist"):
        rb.resolve_manual_audio({})


@pytest.mark.parametrize("env,expected", [
    ({}, "auto"),
    ({"MANUAL_AUDIO_ID": ""}, "auto"),
    ({"MANUAL_AUDIO_ID": "   "}, "auto"),
    ({"MANUAL_AUDIO_ID": "1234567890"}, "manual"),
    ({"MANUAL_AUDIO_ID": "Love Story"}, "manual"),
    ({"SELECTION_MODE": "auto", "MANUAL_AUDIO_ID": "Love Story"}, "auto"),
    ({"SELECTION_MODE": " Manual "}, "manual"),
])
def test_song_box_picks_selection_mode(env, expected):
    assert rb._selection_mode(env) == expected


def test_publishing_workflow_has_one_optional_song_box():
    yaml = pytest.importorskip("yaml")
    from pathlib import Path

    wf = yaml.safe_load(Path(".github/workflows/generate-video.yml").read_text(encoding="utf-8"))
    inputs = wf[True]["workflow_dispatch"]["inputs"]  # PyYAML reads "on" as True
    assert list(inputs) == ["song"]
    assert inputs["song"]["required"] is False
    env = wf["jobs"]["build-and-publish-reel"]["steps"]
    builder = next(s for s in env if s.get("name") == "Run Reel Builder")["env"]
    assert "SELECTION_MODE" not in builder
    assert builder["MANUAL_AUDIO_ID"] == "${{ github.event.inputs.song || '' }}"
