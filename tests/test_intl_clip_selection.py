"""International clip route: selection, fallback, reel length, record, manual IDs."""
import json
from unittest.mock import Mock, patch

import pytest
import requests

import reel_report
import reelbuilder as rb

CHARTS = {
    "us": [{"name": "Choosin' Texas", "artist": "Ella Langley", "genres": ["Country"]},
           {"name": "Janice STFU", "artist": "Drake", "genres": ["Hip-Hop/Rap"]}],
    "gb": [{"name": "Choosin' Texas", "artist": "Ella Langley", "genres": ["Country"]}],
}


def clip(title, seconds, audio_id):
    return {"audio_id": audio_id, "title": title, "duration_in_ms": int(seconds * 1000),
            "audio_type": "original_sound", "on_platform_audio_preview_link": "https://x?sig=S"}


CLIPS = {
    "Choosin' Texas Ella Langley": [clip("Choosin Texas Ella Langley Remix", 20, "112"),
                                    clip("Choosin Texas -Ella Langley", 9.3, "111")],
    "Janice STFU Drake": [clip("Janice STFU - Drake", 19.6, "221")],
}


@pytest.fixture
def route(monkeypatch):
    history = {"used_song_keys": [], "last_candidate_keys": ["meta:old"]}
    searches = []

    def graph_get(path, params, timeout=None):
        assert path == "/ig_audio" and params["audio_type"] == "original_sound"
        assert params["ig_user_id"] == "acct" and timeout and timeout <= 60
        searches.append(params["search_query"])
        return {"data": CLIPS.get(params["search_query"], [])}

    monkeypatch.setattr(requests.sessions.Session, "request",
                        Mock(side_effect=AssertionError("Unexpected live HTTP request")))
    monkeypatch.setattr(rb, "INTL_CLIPS_ENABLED", True)
    monkeypatch.setattr(rb, "REEL_RENDERER", "v2")
    monkeypatch.setattr(rb, "INTL_CHART_COUNTRIES", ["us", "gb"])
    monkeypatch.setattr(rb, "IG_USER_ID", "acct")
    monkeypatch.setattr(rb, "LASTFM_API_KEY", None)
    monkeypatch.setattr(rb, "load_history", lambda: history)
    monkeypatch.setattr(rb, "save_history", Mock())
    monkeypatch.setattr(rb, "chart_songs", lambda h, cc: CHARTS.get(cc, []))
    monkeypatch.setattr(rb, "graph_get", Mock(side_effect=graph_get))
    monkeypatch.setattr(rb.time, "sleep", Mock())
    catalog = Mock(side_effect=lambda state: {**state, "audio_source": "music", "audio_type": "music"})
    monkeypatch.setattr(rb, "_select_catalog_music", catalog)
    return history, searches, catalog


def test_first_chart_hit_with_a_clean_clip_is_used(route):
    history, searches, catalog = route
    state = rb.select_music({"output_video": "x.mp4"})

    catalog.assert_not_called()
    assert searches == ["Choosin' Texas Ella Langley"]
    assert state["audio_id"] == "111"
    assert state["audio_title"] == "Choosin' Texas"
    assert state["audio_duration"] == pytest.approx(9.3)
    assert state["audio_type"] == "original_sound"
    assert state["audio_source"] == "intl_chart"
    assert (state["chart_country"], state["chart_rank"]) == ("us", 1)
    assert state["clip_title"] == "Choosin Texas -Ella Langley"
    assert state["song_mood"] == "unknown"
    assert state["selection_mode"] == "auto"
    assert state["last_candidate_keys"] == ["meta:old"]
    meta = state["audio_metadata"]
    assert (meta["title"], meta["artist"]) == ("Choosin' Texas", "Ella Langley")
    assert "intl_clip chart=US#1 clean title" in state["selection_reason"]
    rb.save_history.assert_called_with(history)


def test_posted_songs_and_clip_ids_are_skipped(route):
    history, searches, _ = route
    history["used_song_keys"] = ["meta:111"]
    state = rb.select_music({})
    # 111 is posted and 112 is a remix, so Choosin' Texas has no usable clip.
    assert searches == ["Choosin' Texas Ella Langley", "Janice STFU Drake"]
    assert state["audio_id"] == "221"
    assert state["audio_title"] == "Janice STFU"

    history["used_song_keys"] = ["text:choosin texas|ella langley", "text:janice stfu|drake"]
    searches.clear()
    assert rb.select_music({})["audio_source"] == "music"
    assert searches == []


def test_no_usable_clip_falls_back_to_catalog_music(route, monkeypatch):
    _, searches, catalog = route
    monkeypatch.setattr(rb, "graph_get", Mock(return_value={"data": []}))
    state = rb.select_music({"output_video": "x.mp4"})
    catalog.assert_called_once()
    assert state["audio_source"] == "music"


@pytest.mark.parametrize("failure", [
    RuntimeError("boom"), requests.ConnectionError("https://graph.facebook.com/?access_token=T"),
])
def test_search_errors_skip_that_song(route, monkeypatch, failure):
    _, _, catalog = route
    calls = []

    def flaky(path, params, timeout=None):
        calls.append(params["search_query"])
        if len(calls) == 1:
            raise failure
        return {"data": CLIPS.get(params["search_query"], [])}
    monkeypatch.setattr(rb, "graph_get", Mock(side_effect=flaky))
    state = rb.select_music({})
    catalog.assert_not_called()
    assert state["audio_id"] == "221"


def test_rate_limit_stops_searching_and_uses_music(route, monkeypatch, capsys):
    _, _, catalog = route
    limited = Mock(side_effect=RuntimeError('Meta GET failed (400):\n{"error": {"code": 4}}'))
    monkeypatch.setattr(rb, "graph_get", limited)
    assert rb.select_music({})["audio_source"] == "music"
    assert limited.call_count == 1
    assert "limiting requests" in capsys.readouterr().out


def test_unexpected_failure_never_blocks_the_reel(route, monkeypatch, capsys):
    _, _, catalog = route
    monkeypatch.setattr(rb, "chart_songs", Mock(side_effect=ValueError("https://secret")))
    assert rb.select_music({})["audio_source"] == "music"
    out = capsys.readouterr().out
    assert "failed (ValueError)" in out and "secret" not in out


def test_switched_off_goes_straight_to_music(route, monkeypatch):
    _, searches, catalog = route
    monkeypatch.setattr(rb, "INTL_CLIPS_ENABLED", False)
    assert rb.select_music({})["audio_source"] == "music"
    assert searches == []


def test_search_cap_limits_requests(route, monkeypatch):
    _, searches, catalog = route
    monkeypatch.setattr(rb, "INTL_MAX_SEARCHES", 1)
    monkeypatch.setattr(rb, "graph_get", Mock(return_value={"data": []}))
    rb.select_music({})
    assert rb.graph_get.call_count == 1
    catalog.assert_called_once()


@pytest.mark.parametrize("audio_type, duration, expected", [
    ("original_sound", 9.3, 9), ("original_sound", 19.99, 19), ("original_sound", 30.0, 30),
    ("original_sound", 45.0, 30), ("original_sound", 7.5, 8),
    ("music", 200.0, 15), (None, 12.9, 12),
])
def test_reel_length_follows_the_clip(audio_type, duration, expected):
    with patch.object(rb, "REEL_MAX_DURATION", 15.0), patch.object(rb.subprocess, "run") as run:
        run.return_value.stdout = json.dumps({"v2_story": {"mood": "love"}, "final_duration": expected})
        rb.prepare_v2({"audio_duration": duration, "audio_type": audio_type}, plan_only=True)
    command = run.call_args.args[0]
    assert command[command.index("--seconds") + 1] == str(expected)


def test_record_keeps_audio_source_and_blocks_the_song():
    history = {"reels": [], "used_song_keys": []}
    meta = {"audio_id": "111", "title": "Choosin' Texas", "artist": "Ella Langley",
            "clip_title": "Choosin Texas -Ella Langley", "audio_type": "original_sound"}
    state = {"media_id": "reel", "audio_id": "111", "audio_title": "Choosin' Texas",
             "audio_metadata": meta, "audio_duration": 9.3, "final_duration": 9,
             "audio_type": "original_sound", "audio_source": "intl_chart",
             "chart_country": "us", "chart_rank": 2, "clip_title": "Choosin Texas -Ella Langley"}
    with patch.object(rb, "load_history", return_value=history), patch.object(rb, "save_history"):
        rb.record_new_reel(state)
    record = history["reels"][0]
    assert record["artist"] == "Ella Langley"
    assert (record["audio_type"], record["audio_source"]) == ("original_sound", "intl_chart")
    assert (record["chart_country"], record["chart_rank"]) == ("us", 2)
    assert record["clip_title"] == "Choosin Texas -Ella Langley"
    assert record["video_duration_s"] == 9
    assert {"meta:111", "text:choosin texas|ella langley"} <= set(history["used_song_keys"])


def test_older_records_default_to_music():
    history = {"reels": []}
    with patch.object(rb, "load_history", return_value=history), patch.object(rb, "save_history"):
        rb.record_new_reel({"media_id": "reel", "audio_metadata": {"title": "Song"}})
    assert history["reels"][0]["audio_type"] == "music"


@pytest.fixture
def manual(monkeypatch):
    monkeypatch.setattr(requests.sessions.Session, "request",
                        Mock(side_effect=AssertionError("Unexpected live HTTP request")))
    monkeypatch.setattr(rb, "IG_USER_ID", "acct")
    monkeypatch.setattr(rb, "REEL_RENDERER", "v2")
    monkeypatch.setattr(rb, "load_history", lambda: {"used_song_keys": []})

    def run(raw, reply):
        get = Mock(return_value=reply)
        monkeypatch.setattr(rb, "MANUAL_AUDIO_ID", raw)
        monkeypatch.setattr(rb, "graph_get", get)
        return rb.resolve_manual_audio({}), get
    return run


def test_manual_audio_id_lookup_sends_user_id(manual):
    state, get = manual("1333369742251970", {
        "audio_id": "1333369742251970", "title": "Panchayithi", "display_artist": "Suresh",
        "duration_in_ms": 265882, "audio_type": "music"})
    assert get.call_args.args[1]["user_id"] == "acct"
    assert "audio_type" in get.call_args.args[1]["fields"]
    assert (state["audio_type"], state["audio_source"]) == ("music", "manual")
    assert state["clip_title"] is None


def test_manual_clip_id_is_used_as_a_clip(manual):
    state, _ = manual("834385119289748", {
        "audio_id": "834385119289748", "title": "Choosin Texas -Ella Langley",
        "duration_in_ms": 9300, "audio_type": "original_sound", "ig_username": "uploader",
        "artist": "uploader", "display_artist": "uploader"})
    assert state["audio_type"] == "original_sound"
    assert not {"artist", "display_artist"} & set(state["audio_metadata"])
    assert state["audio_id"] == "834385119289748"
    assert state["clip_title"] == state["audio_title"] == "Choosin Texas -Ella Langley"
    assert rb._artist(state["audio_metadata"]) == ""


def test_manual_clip_shorter_than_a_reel_is_refused(manual):
    with pytest.raises(RuntimeError, match="lasts 6.0s"):
        manual("999", {"audio_id": "999", "title": "Short", "duration_in_ms": 6000,
                       "audio_type": "original_sound"})


def test_report_groups_by_audio_source_and_length():
    def reel(source, seconds):
        snap = {"age_hours": 24, "views": 100, "reach": 80, "likes": 1, "comments": 0,
                "shares": 2, "saved": 0, "ig_reels_avg_watch_time": 5000}
        return {"v2_story": {"premise": "p"}, "audio_source": source,
                "video_duration_s": seconds, "snapshot_24h": snap}
    text = reel_report.format_report([reel("intl_chart", 9), reel("music", 15), reel(None, 28)])
    assert "Audio source | N |" in text
    for name in ("intl_chart", "music", "(unrecorded)"):
        assert f"  • {name} |" in text
    assert "  • 8-15s |" in text and "  • 23-30s |" in text


def test_song_posted_under_another_listing_is_skipped(route, monkeypatch):
    history, searches, _ = route
    history["used_song_keys"] = ["mbid:m-texas"]
    monkeypatch.setattr(rb, "_lastfm_for", lambda h, track, title, artist:
                        {"mbid": "m-texas"} if title == "Choosin' Texas" else None)
    state = rb.select_music({})
    assert state["audio_id"] == "221"
    assert searches == ["Choosin' Texas Ella Langley", "Janice STFU Drake"]


def test_stock_renderer_keeps_catalog_music(route, monkeypatch):
    _, searches, catalog = route
    monkeypatch.setattr(rb, "REEL_RENDERER", "clips")
    assert rb.select_music({})["audio_source"] == "music"
    assert searches == []


def test_manual_clip_is_refused_on_the_stock_renderer(manual, monkeypatch):
    monkeypatch.setattr(rb, "REEL_RENDERER", "clips")
    with pytest.raises(RuntimeError, match="REEL_RENDERER=v2"):
        manual("834", {"audio_id": "834", "title": "Clip", "duration_in_ms": 9300,
                       "audio_type": "original_sound"})


def test_chart_record_blocks_later_spellings():
    history = {"reels": [], "used_song_keys": []}
    meta = {"audio_id": "111", "title": "Song (feat. Guest)", "artist": "Artist & Guest",
            "audio_type": "original_sound"}
    state = {"media_id": "reel", "audio_metadata": meta, "audio_source": "intl_chart"}
    with patch.object(rb, "load_history", return_value=history), patch.object(rb, "save_history"):
        rb.record_new_reel(state)
    later = {"us": [{"name": "Song", "artist": "Artist", "genres": []}]}
    assert rb.international_hits(later, set(history["used_song_keys"])) == []


def test_manual_clips_with_generic_titles_are_told_apart(manual, monkeypatch):
    history = {"reels": [], "used_song_keys": []}
    reply = {"title": "Original audio", "duration_in_ms": 9300,
             "audio_type": "original_sound", "display_artist": "uploader"}
    state, _ = manual("100", {**reply, "audio_id": "100"})
    with patch.object(rb, "load_history", return_value=history), patch.object(rb, "save_history"):
        rb.record_new_reel({**state, "media_id": "reel"})
    assert history["used_song_keys"] == ["meta:100"]

    monkeypatch.setattr(rb, "load_history", lambda: history)
    assert manual("200", {**reply, "audio_id": "200"})[0]["audio_id"] == "200"
    with pytest.raises(RuntimeError, match="already been"):
        manual("100", {**reply, "audio_id": "100"})
