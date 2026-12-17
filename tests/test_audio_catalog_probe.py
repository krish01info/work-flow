from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

import audio_catalog_probe as probe

TOKEN = "fake-secret-token"
SIGNED = "https://cdn.example.test/a.mp3?sig=SIGNED"


def _response(status, payload):
    response = Mock(ok=200 <= status < 300, status_code=status)
    response.json.return_value = payload
    return response


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("META_ACCESS_TOKEN", TOKEN)
    monkeypatch.setenv("INSTAGRAM_USER_ID", "123")
    monkeypatch.setattr(
        requests.sessions.Session, "request",
        Mock(side_effect=AssertionError("Unexpected live HTTP request")),
    )


def test_lists_both_types_without_links_or_token(env, monkeypatch, capsys):
    track = {"audio_id": "42", "title": "Hook clip", "display_artist": "Someone",
             "duration_in_ms": 14500, "download_url": SIGNED,
             "on_platform_audio_preview_link": SIGNED}
    get = Mock(return_value=_response(200, {"data": [track]}))
    monkeypatch.setattr(requests, "get", get)

    assert probe.main() == 0
    out = capsys.readouterr().out
    assert "Hook clip" in out and "14.5s" in out and "42" in out
    assert "preview download" in out
    assert TOKEN not in out and "SIGNED" not in out and "https://" not in out
    types = [call.kwargs["params"]["audio_type"] for call in get.call_args_list]
    assert types == ["original_sound", "music"]


def test_falls_back_to_second_user_param_and_hides_error_details(env, monkeypatch, capsys):
    failed = _response(400, {"error": {"code": 100, "message": "bad param"}})
    good = _response(200, {"audio": [{"id": "7", "title": "Song", "duration_ms": 30000}]})
    get = Mock(side_effect=[failed, good, failed, good])
    monkeypatch.setattr(requests, "get", get)

    assert probe.main() == 0
    out = capsys.readouterr().out
    assert "with user_id: failed (HTTP 400, code 100)" in out
    assert "bad param" not in out
    assert "with ig_user_id: 1 items" in out
    assert TOKEN not in out


def test_error_message_echoing_secrets_is_never_printed(env, monkeypatch, capsys):
    echo = _response(400, {"error": {"code": 190, "error_subcode": 463,
                                     "message": f"bad token {TOKEN} at {SIGNED}"}})
    monkeypatch.setattr(requests, "get", Mock(return_value=echo))

    assert probe.main() == 1
    out = capsys.readouterr().out
    assert "failed (HTTP 400, code 190, error_subcode 463)" in out
    assert TOKEN not in out and "SIGNED" not in out and "https://" not in out


def test_list_reply_and_other_duration_formats_are_read(env, monkeypatch, capsys):
    tracks = [{"id": "1", "title": "A", "duration_in_ms": "12000"},
              {"id": "2", "title": "B", "duration": 40}]
    monkeypatch.setattr(requests, "get", Mock(return_value=_response(200, tracks)))

    assert probe.main() == 0
    out = capsys.readouterr().out
    assert "2 items, median 26.0s, shortest 12.0s, longest 40.0s" in out


def test_unexpected_reply_type_is_reported_not_raised(env, monkeypatch, capsys):
    monkeypatch.setattr(requests, "get", Mock(return_value=_response(200, "oops")))

    assert probe.main() == 1
    assert "unexpected reply" in capsys.readouterr().out


def test_network_error_shows_only_its_type(env, monkeypatch, capsys):
    error = requests.ConnectionError(f"https://graph.facebook.com/?access_token={TOKEN}")
    monkeypatch.setattr(requests, "get", Mock(side_effect=error))

    assert probe.main() == 1
    out = capsys.readouterr().out
    assert "failed (ConnectionError)" in out
    assert TOKEN not in out


def test_missing_credentials_stop_before_any_request(monkeypatch, capsys):
    monkeypatch.delenv("META_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("INSTAGRAM_USER_ID", raising=False)
    get = Mock()
    monkeypatch.setattr(requests, "get", get)

    assert probe.main() == 1
    get.assert_not_called()


def test_summary_counts_short_items():
    items = [{"duration_in_ms": ms} for ms in (10000, 25000, 40000)] + [{}]
    assert probe.summary(items) == (
        "4 items, median 25.0s, shortest 10.0s, longest 40.0s, "
        "2 of 3 are 30s or shorter"
    )


def test_summary_median_of_even_count_is_the_midpoint():
    items = [{"duration_in_ms": 10000}, {"duration_in_ms": 50000}]
    assert probe.summary(items).startswith("2 items, median 30.0s,")


def _chart_reply(*rows):
    reply = Mock(status_code=200)
    reply.raise_for_status.return_value = None
    reply.json.return_value = {"feed": {"results": [
        {"name": n, "artistName": a, "genres": []} for n, a in rows]}}
    return reply


def _fake_get(charts, clips_by_query, graph_error=None):
    calls = []

    def get(url, params=None, timeout=None):
        calls.append((url, dict(params or {})))
        if "marketingtools.apple.com" in url:
            cc = url.split("/api/v2/")[1].split("/")[0]
            return _chart_reply(*charts.get(cc, []))
        if graph_error:
            return _response(*graph_error)
        return _response(200, {"data": clips_by_query.get(params["search_query"], [])})
    return get, calls


def _clip(title, seconds, audio_id):
    return {"audio_id": audio_id, "title": title, "duration_in_ms": int(seconds * 1000),
            "on_platform_audio_preview_link": SIGNED}


def test_international_mode_picks_clips_and_paces_requests(env, monkeypatch, capsys, tmp_path):
    history = tmp_path / "history.json"
    history.write_text('{"used_song_keys": ["text:old song|old artist"]}', encoding="utf-8")
    charts = {"us": [("Choosin' Texas", "Ella Langley"), ("Old Song", "Old Artist"),
                     ("Jingle Bell Rock", "Bobby Helms"), ("Janice STFU", "Drake")],
              "gb": [("Choosin' Texas", "Ella Langley")]}
    clips = {
        "Choosin' Texas Ella Langley": [_clip("Choosin Texas -Ella Langley", 9.3, "111"),
                                        _clip("Choosin Texas Ella Langley Remix", 20, "112")],
        "Janice STFU Drake": [_clip("Drake - Janice STFU Remix", 27.4, "221")],
    }
    get, calls = _fake_get(charts, clips)
    monkeypatch.setattr(requests, "get", get)
    sleeps = []

    code = probe.run_international(TOKEN, "123", "v24.0", countries=("us", "gb"),
                                   history_path=history, sleep=sleeps.append)

    assert code == 0
    out = capsys.readouterr().out
    graph = [p for u, p in calls if "graph.facebook.com" in u]
    assert [p["search_query"] for p in graph] == ["Choosin' Texas Ella Langley", "Janice STFU Drake"]
    assert all(p["audio_type"] == "original_sound" and p["ig_user_id"] == "123" for p in graph)
    assert len(sleeps) == 1 and 0 < sleeps[0] <= 2
    assert "PICK    9.3s | Choosin Texas -Ella Langley" in out
    assert "skip   20.0s | Choosin Texas Ella Langley Remix" in out
    assert "A daily run would use: Choosin' Texas — Ella Langley, clip 111 (9.3s)" in out
    assert "Clips skipped, labelled 'remix': 2" in out
    assert "Searched 2 songs" in out and "1 had a usable clip" in out
    assert TOKEN not in out and "SIGNED" not in out


def test_international_mode_respects_search_cap(env, monkeypatch, capsys, tmp_path):
    charts = {"us": [(f"Song {i}", f"Artist {i}") for i in range(5)]}
    get, calls = _fake_get(charts, {})
    monkeypatch.setattr(requests, "get", get)

    code = probe.run_international(TOKEN, "123", "v24.0", countries=("us",), max_searches=2,
                                   history_path=tmp_path / "missing.json", sleep=lambda s: None)

    assert code == 1
    assert len([u for u, _ in calls if "graph.facebook.com" in u]) == 2
    out = capsys.readouterr().out
    assert "Stopped: reached 2 searches." in out
    assert "Clips skipped, no clips found: 2" in out


def test_international_mode_stops_when_meta_limits_requests(env, monkeypatch, capsys, tmp_path):
    charts = {"us": [("Song A", "Artist A"), ("Song B", "Artist B")]}
    get, calls = _fake_get(charts, {}, graph_error=(400, {"error": {"code": 4, "message": TOKEN}}))
    monkeypatch.setattr(requests, "get", get)

    assert probe.run_international(TOKEN, "123", "v24.0", countries=("us",),
                                   history_path=tmp_path / "h.json", sleep=lambda s: None) == 1
    out = capsys.readouterr().out
    assert len([u for u, _ in calls if "graph.facebook.com" in u]) == 1
    assert "Stopped: Meta is limiting requests." in out
    assert TOKEN not in out


def test_international_mode_survives_a_failed_chart(env, monkeypatch, capsys, tmp_path):
    def get(url, params=None, timeout=None):
        if "marketingtools.apple.com" in url:
            raise requests.ConnectionError("down")
        raise AssertionError("no Meta call expected")
    monkeypatch.setattr(requests, "get", get)

    assert probe.run_international(TOKEN, "123", "v24.0", countries=("us",),
                                   history_path=tmp_path / "h.json", sleep=lambda s: None) == 1
    out = capsys.readouterr().out
    assert "Chart US: failed (ConnectionError)" in out
    assert "Searched 0 songs" in out


def test_unreadable_history_is_reported_not_assumed_empty(env, monkeypatch, capsys, tmp_path):
    bad = tmp_path / "history.json"
    bad.write_text("{not json", encoding="utf-8")
    assert probe.used_song_keys(bad) is None
    assert probe.used_song_keys(tmp_path / "missing.json") is None
    get, _ = _fake_get({"us": []}, {})
    monkeypatch.setattr(requests, "get", get)

    probe.run_international(TOKEN, "123", "v24.0", countries=("us",), history_path=bad,
                            sleep=lambda s: None)
    assert "NOT checked against songs already posted" in capsys.readouterr().out


def test_previously_posted_clip_id_is_not_recommended(env, monkeypatch, capsys, tmp_path):
    history = tmp_path / "history.json"
    history.write_text('{"used_song_keys": ["meta:111"]}', encoding="utf-8")
    clips = {"Song Artist": [_clip("Song - Artist", 15, "111"), _clip("Artist - Song", 20, "222")]}
    get, _ = _fake_get({"us": [("Song", "Artist")]}, clips)
    monkeypatch.setattr(requests, "get", get)

    assert probe.run_international(TOKEN, "123", "v24.0", countries=("us",),
                                   history_path=history, sleep=lambda s: None) == 0
    out = capsys.readouterr().out
    assert "skip   15.0s | Song - Artist" in out and "already posted" in out
    assert "clip 222 (20.0s)" in out


class _FakeTime:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def test_budget_stops_before_sleeping_past_it_and_bounds_timeout(env, monkeypatch, capsys, tmp_path):
    fake = _FakeTime()
    timeouts = []
    charts = {"us": [(f"Song {i}", f"Artist {i}") for i in range(5)]}
    get, _ = _fake_get(charts, {})

    def timed_get(url, params=None, timeout=None):
        if "graph.facebook.com" in url:
            timeouts.append(timeout)
            fake.now += 1.5          # each search takes 1.5 s
        return get(url, params, timeout)
    monkeypatch.setattr(requests, "get", timed_get)

    probe.run_international(TOKEN, "123", "v24.0", countries=("us",), budget=6.0, gap=2.0,
                            history_path=tmp_path / "h.json", sleep=fake.sleep, clock=fake.clock)

    out = capsys.readouterr().out
    assert "Stopped: reached the 6s time budget." in out
    # Searches start at 0, 2 and 4 s with only the remaining time as timeout;
    # at 5.5 s the next 0.5 s wait would leave under a second, so it stops.
    assert timeouts == [6.0, 4.0, 2.0]
    assert fake.sleeps == [0.5, 0.5]
    assert fake.now == 5.5


def test_main_routes_international_flag(env, monkeypatch):
    seen = {}
    monkeypatch.setattr(probe, "run_international",
                        lambda *a, **k: seen.update(k) or 0)
    assert probe.main(["--international", "--countries", "US, gb", "--max-searches", "5"]) == 0
    assert seen == {"countries": ("us", "gb"), "max_searches": 5}


def test_workflow_offers_international_and_trending_modes():
    workflow = Path(".github/workflows/check-trending-audio.yml").read_text(encoding="utf-8")
    assert "default: international" in workflow
    assert "python -B audio_catalog_probe.py --international" in workflow
    assert "MODE: ${{ inputs.mode || 'international' }}" in workflow


def test_workflow_is_manual_read_only_and_separate():
    workflow = Path(".github/workflows/check-trending-audio.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch:" in workflow
    assert "schedule:" not in workflow
    assert "contents: read" in workflow
    assert "persist-credentials: false" in workflow
    assert "python -B audio_catalog_probe.py" in workflow
    assert "reel-pipeline" not in workflow
