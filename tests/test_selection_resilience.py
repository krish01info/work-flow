"""Checks for network blips, bad durations, manual matching and score ranges."""

from unittest.mock import Mock

import pytest
import requests

import reel_insights
import reelbuilder as rb
from song_selection import duration_seconds, fetch_meta_catalog


def track(audio_id, title, **fields):
    return {"audio_id": audio_id, "title": title, "artist": "Artist", "duration_ms": 9000, **fields}


@pytest.fixture
def selection(monkeypatch):
    history = {}
    graph_get = Mock()
    monkeypatch.setattr(
        requests.sessions.Session, "request",
        Mock(side_effect=AssertionError("Unexpected live HTTP request")),
    )
    monkeypatch.setattr(rb, "graph_get", graph_get)
    monkeypatch.setattr(rb, "load_history", lambda: history)
    monkeypatch.setattr(rb, "save_history", Mock())
    monkeypatch.setattr(rb, "load_chart_index", lambda _: {})
    monkeypatch.setattr(rb, "LASTFM_API_KEY", "")
    monkeypatch.setattr(rb, "IG_USER_ID", "test-user")
    monkeypatch.setattr(rb, "AUDIO_MAX_PAGES", 4)
    monkeypatch.setattr(rb, "MAX_SONG_SECONDS", 480)
    monkeypatch.setattr(rb.random, "random", lambda: 0.9)
    return history, graph_get


# ── O2 / A8: catalog pages ───────────────────────────────────

@pytest.mark.parametrize("error", [requests.Timeout("t"), requests.ConnectionError("c")])
def test_later_catalog_page_network_error_keeps_earlier_pages(error):
    graph_get = Mock(side_effect=[
        {"data": [track("101", "A")], "paging": {"cursors": {"after": "next"}}},
        error,
    ])
    tracks = fetch_meta_catalog(graph_get, user_id="u", audio_type="music", limit=10, max_pages=4)
    assert [t["audio_id"] for t in tracks] == ["101"]


def test_first_catalog_page_network_error_still_stops_the_run():
    error = requests.Timeout("t")
    with pytest.raises(requests.Timeout) as raised:
        fetch_meta_catalog(Mock(side_effect=error), user_id="u", audio_type="music",
                           limit=10, max_pages=4)
    assert raised.value is error


# ── O2 / A6: waiting for Instagram ───────────────────────────

@pytest.fixture
def container(monkeypatch):
    monkeypatch.setattr(rb.time, "sleep", lambda _: None)
    graph_get = Mock()
    monkeypatch.setattr(rb, "graph_get", graph_get)
    return graph_get


def test_container_wait_retries_a_brief_network_error(container):
    container.side_effect = [
        requests.Timeout("t"), {"status_code": "IN_PROGRESS"},
        requests.ConnectionError("c"), requests.Timeout("t"), {"status_code": "FINISHED"},
    ]
    assert rb.wait_for_container({"container_id": "c1"})["status"] == "FINISHED"


def test_container_wait_stops_after_three_network_errors_in_a_row(container):
    container.side_effect = [requests.Timeout("t")] * 3
    with pytest.raises(requests.Timeout):
        rb.wait_for_container({"container_id": "c1"})
    assert container.call_count == 3


def test_container_wait_uses_a_wall_clock_limit(container, monkeypatch):
    now = {"t": 0.0}
    monkeypatch.setattr(rb.time, "monotonic", lambda: now["t"])
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        now["t"] += seconds

    monkeypatch.setattr(rb.time, "sleep", sleep)

    def slow_check(*_, **__):
        now["t"] += 5.0       # each status request takes 5 s
        return {"status_code": "IN_PROGRESS"}

    container.side_effect = slow_check
    with pytest.raises(TimeoutError):
        rb.wait_for_container({"container_id": "c1"})
    # 15 s per cycle fits 60 cycles in 900 s; no sleep runs past the limit.
    assert container.call_count == 60
    assert now["t"] == pytest.approx(900.0)
    assert all(0 <= s <= 10 for s in sleeps)


# ── A6: Last.fm time budget ──────────────────────────────────

def test_lastfm_lookups_stop_when_the_time_budget_is_used(selection, monkeypatch):
    _, graph_get = selection
    graph_get.return_value = [track("101", "A"), track("102", "B"), track("103", "C")]
    monkeypatch.setattr(rb, "LASTFM_API_KEY", "test-only")
    monkeypatch.setattr(rb, "LASTFM_TIME_BUDGET_SECONDS", 10)
    clock = iter([0.0, 1.0, 11.0, 12.0])
    monkeypatch.setattr(rb.time, "monotonic", lambda: next(clock))
    lookups = Mock(return_value=None)
    monkeypatch.setattr(rb, "_enrich_lastfm", lookups)

    rb.select_music({})

    assert lookups.call_count == 1


# ── A7: durations ────────────────────────────────────────────

@pytest.mark.parametrize("fields,expected", [
    ({"duration_ms": "12500"}, 12.5),
    ({"duration_in_ms": 0, "duration": 20}, 20.0),
    ({"duration_ms": "long"}, None),
    ({"duration_ms": -5}, None),
    ({"duration_ms": float("inf")}, None),
    ({"duration": float("nan")}, None),
    ({"duration": True}, None),
    ({}, None),
])
def test_duration_accepts_only_usable_positive_values(fields, expected):
    assert duration_seconds(fields) == expected


def test_top_candidate_without_duration_falls_back_to_the_next(selection):
    _, graph_get = selection
    graph_get.return_value = [
        {"audio_id": "101", "title": "No Length", "artist": "Artist"},
        track("102", "Has Length", duration_ms="15000"),
    ]
    result = rb.select_music({})
    assert (result["audio_id"], result["audio_duration"]) == ("102", 15.0)


def test_too_long_tracks_are_not_restored_by_the_library_fallback(selection):
    _, graph_get = selection
    graph_get.return_value = [
        track("101", "Mix", duration_ms=600_000),
        track("102", "Library", download_url="d"),
    ]
    assert rb.select_music({})["audio_id"] == "102"


# ── A9: manual title search ──────────────────────────────────

def test_manual_search_prefers_the_closer_title(selection, monkeypatch):
    _, graph_get = selection
    monkeypatch.setattr(rb, "MANUAL_AUDIO_ID", "Love Story")
    graph_get.return_value = [
        track("101", "Love"), track("102", ""), track("103", "Love Story Extended"),
    ]
    assert rb.resolve_manual_audio({})["audio_id"] == "103"


def test_manual_search_rejects_a_short_partial_match(selection, monkeypatch):
    _, graph_get = selection
    monkeypatch.setattr(rb, "MANUAL_AUDIO_ID", "Love Story")
    graph_get.return_value = [track("101", "Love"), track("102", "")]
    with pytest.raises(RuntimeError, match="not found in Meta's current catalog"):
        rb.resolve_manual_audio({})


def test_manual_search_rejects_an_empty_query(selection, monkeypatch):
    _, graph_get = selection
    monkeypatch.setattr(rb, "MANUAL_AUDIO_ID", "!!!")
    graph_get.return_value = [track("101", "")]
    with pytest.raises(RuntimeError, match="no letters or numbers"):
        rb.resolve_manual_audio({})


# ── A11: persistence score range ─────────────────────────────

def test_persistence_stays_in_range_when_today_has_fewer_candidates():
    old_run = {"candidates": [{"key": f"meta:{i}", "rank": i} for i in range(1, 101)]}
    score = rb._persistence_score("meta:100", [old_run], n=1)
    assert 0.0 <= score <= 1.0
    assert score == pytest.approx(0.5)


# ── A12: malformed watch-time replies ────────────────────────

def test_malformed_watch_time_keeps_core_counts():
    def graph_get(path, params):
        if "ig_reels_avg_watch_time" in params["metric"]:
            return {"data": [None, "x", {"name": "ig_reels_avg_watch_time", "values": [5]},
                             {"name": 3, "value": 1}]}
        return {"data": [{"name": "views", "values": [{"value": 12}]},
                         {"name": "reach", "values": [{"value": 10}]}]}

    result = reel_insights.fetch_insights("123", graph_get=graph_get)

    assert (result["views"], result["reach"]) == (12, 10)
    assert result["ig_reels_avg_watch_time"] is None


def test_manual_partial_match_is_refused_when_a_catalog_page_failed(selection, monkeypatch):
    _, graph_get = selection
    monkeypatch.setattr(rb, "MANUAL_AUDIO_ID", "Love Story")
    graph_get.side_effect = [
        {"data": [track("101", "Love Story Extended")], "paging": {"cursors": {"after": "p2"}}},
        requests.Timeout("t"),
    ]
    with pytest.raises(RuntimeError, match="part of Meta's catalog failed to load"):
        rb.resolve_manual_audio({})


def test_manual_exact_match_is_still_used_when_a_catalog_page_failed(selection, monkeypatch):
    _, graph_get = selection
    monkeypatch.setattr(rb, "MANUAL_AUDIO_ID", "Love Story")
    graph_get.side_effect = [
        {"data": [track("101", "Love Story")], "paging": {"cursors": {"after": "p2"}}},
        requests.Timeout("t"),
    ]
    assert rb.resolve_manual_audio({})["audio_id"] == "101"


def test_lastfm_lookup_uses_only_the_time_left(monkeypatch):
    monkeypatch.setattr(rb.time, "monotonic", lambda: 100.0)
    response = Mock(status_code=200)
    response.json.return_value = {"track": {"listeners": "5"}}
    get = Mock(return_value=response)
    monkeypatch.setattr(requests, "get", get)

    rb._enrich_lastfm("Song", "Artist", "test-key", deadline=104.0)
    assert get.call_args.kwargs["timeout"] == pytest.approx(4.0)

    get.reset_mock()
    assert rb._enrich_lastfm("Song", "Artist", "test-key", deadline=100.5) is None
    get.assert_not_called()


def test_lastfm_rate_limit_is_not_retried_without_time_left(monkeypatch):
    monkeypatch.setattr(rb.time, "monotonic", lambda: 100.0)
    monkeypatch.setattr(rb.time, "sleep", Mock(side_effect=AssertionError("no retry wait")))
    get = Mock(return_value=Mock(status_code=429))
    monkeypatch.setattr(requests, "get", get)

    assert rb._enrich_lastfm("Song", "Artist", "test-key", deadline=102.0) is None
    assert get.call_count == 1


def test_catalog_is_incomplete_when_the_page_limit_stops_it():
    page = {"data": [track("101", "A")],
            "paging": {"cursors": {"after": "more"}, "next": "https://graph.test/next"}}
    status = {}
    fetch_meta_catalog(Mock(return_value=page), user_id="u", audio_type="music",
                       limit=10, max_pages=1, status=status)
    assert status == {"complete": False}


def test_catalog_is_incomplete_when_a_page_only_repeats_but_has_a_cursor():
    first = {"data": [track("101", "A")], "paging": {"cursors": {"after": "p2"}}}
    repeat = {"data": [track("101", "A")],
              "paging": {"cursors": {"after": "p3"}, "next": "https://graph.test/p3"}}
    status = {}
    fetch_meta_catalog(Mock(side_effect=[first, repeat]), user_id="u", audio_type="music",
                       limit=10, max_pages=4, status=status)
    assert status == {"complete": False}


def test_catalog_is_complete_when_meta_has_no_next_page():
    status = {}
    fetch_meta_catalog(Mock(return_value={"data": [track("101", "A")]}), user_id="u",
                       audio_type="music", limit=10, max_pages=4, status=status)
    assert status == {"complete": True}


def test_untitled_tracks_are_not_identified_by_artist_alone():
    from song_metadata import all_song_keys

    keys = all_song_keys({"audio_id": "5", "title": "", "display_artist": "Artist A"})
    assert keys == {"meta:5"}


def test_cursor_without_next_link_on_the_last_page_is_complete():
    page = {"data": [track("101", "A")], "paging": {"cursors": {"after": "end"}}}
    status = {}
    fetch_meta_catalog(Mock(return_value=page), user_id="u", audio_type="music",
                       limit=10, max_pages=1, status=status)
    assert status == {"complete": True}


def test_later_page_failure_is_incomplete_even_after_a_terminal_cursor():
    first = {"data": [track("101", "A")], "paging": {"cursors": {"after": "p2"}}}
    status = {}
    fetch_meta_catalog(Mock(side_effect=[first, requests.Timeout("t")]), user_id="u",
                       audio_type="music", limit=10, max_pages=4, status=status)
    assert status == {"complete": False}


def test_container_status_request_timeout_fits_the_time_left(container, monkeypatch):
    now = {"t": 0.0}
    monkeypatch.setattr(rb.time, "monotonic", lambda: now["t"])
    monkeypatch.setattr(rb.time, "sleep", lambda s: now.update(t=now["t"] + s))
    timeouts = []

    def check(*_, timeout=None):
        timeouts.append(timeout)
        if len(timeouts) == 1:
            now["t"] = 885.0      # the 10 s wait then leaves 5 s
            return {"status_code": "IN_PROGRESS"}
        return {"status_code": "FINISHED"}

    container.side_effect = check
    assert rb.wait_for_container({"container_id": "c1"})["status"] == "FINISHED"
    assert timeouts == [60.0, pytest.approx(5.0)]


def test_graph_get_passes_a_custom_timeout_only_when_given(monkeypatch):
    monkeypatch.setattr(rb, "META_ACCESS_TOKEN", "fake-token")
    get = Mock(return_value=Mock(ok=True, **{"json.return_value": {}}))
    monkeypatch.setattr(requests, "get", get)

    rb.graph_get("/x")
    rb.graph_get("/x", timeout=7.5)

    assert [c.kwargs["timeout"] for c in get.call_args_list] == [60, 7.5]


def test_next_link_without_a_cursor_is_incomplete():
    page = {"data": [track("101", "A")], "paging": {"next": "https://graph.test/next"}}
    status = {}
    tracks = fetch_meta_catalog(Mock(return_value=page), user_id="u", audio_type="music",
                                limit=10, max_pages=4, status=status)
    assert [t["audio_id"] for t in tracks] == ["101"]
    assert status == {"complete": False}
