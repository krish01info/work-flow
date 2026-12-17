from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
import requests

import reelbuilder as rb


@pytest.fixture
def lastfm_reply(monkeypatch):
    def reply(body):
        response = Mock(status_code=200)
        response.json.return_value = body
        monkeypatch.setattr(requests, "get", Mock(return_value=response))
    return reply


@pytest.mark.parametrize("body", [
    [], "text", {"track": None}, {"track": []}, {"error": 6, "message": "not found"},
])
def test_unusable_reply_is_treated_as_no_match(lastfm_reply, body):
    lastfm_reply(body)
    assert rb._enrich_lastfm("Song", "Artist", "test-key") is None


def test_malformed_fields_become_missing_values(lastfm_reply):
    lastfm_reply({"track": {
        "playcount": "lots", "listeners": None, "toptags": "",
        "album": "none", "mbid": 7,
    }})

    result = rb._enrich_lastfm("Song", "Artist", "test-key")

    assert {k: result[k] for k in ("playcount", "listeners", "tags", "release_date", "mbid")} == {
        "playcount": None, "listeners": None, "tags": [], "release_date": None, "mbid": None,
    }


def test_valid_reply_keeps_counts_and_single_tag(lastfm_reply):
    lastfm_reply({"track": {
        "playcount": "1200", "listeners": "300", "mbid": "abc",
        "toptags": {"tag": {"name": " pop "}}, "album": {"releasedate": " 2024 "},
    }})

    result = rb._enrich_lastfm("Song", "Artist", "test-key")

    assert (result["playcount"], result["listeners"], result["tags"]) == (1200, 300, ["pop"])
    assert (result["mbid"], result["release_date"]) == ("abc", "2024")
    assert result["cached_at"].endswith("Z") and "+00:00" not in result["cached_at"]


def test_transport_error_message_hides_the_api_key(monkeypatch, capsys):
    monkeypatch.setattr(requests, "get", Mock(side_effect=requests.ConnectionError(
        "Max retries exceeded with url: /2.0/?api_key=secret-key"
    )))

    assert rb._enrich_lastfm("Song", "Artist", "secret-key") is None
    assert "secret-key" not in capsys.readouterr().out


def test_utcnow_helper_is_naive_utc():
    now = rb._utcnow()
    aware = datetime.now(timezone.utc).replace(tzinfo=None)
    assert now.tzinfo is None
    assert abs((aware - now).total_seconds()) < 5
