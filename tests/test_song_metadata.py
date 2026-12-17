from song_metadata import all_song_keys, chart_score, is_library_track, song_key, track_artist


def test_deduplication_preserves_all_identity_tiers():
    track = {"audio_id": "42", "title": "  Night! Shift ", "artist": "A. Name "}
    lastfm = {"mbid": "example-mbid"}

    assert song_key(track, lastfm) == "meta:42"
    assert all_song_keys(track, lastfm) == {
        "meta:42", "mbid:example-mbid", "text:night shift|a name",
    }
    track.pop("audio_id")
    assert song_key(track, lastfm) == "mbid:example-mbid"
    assert song_key(track) == "text:night shift|a name"
    assert not all_song_keys({})


def test_display_artist_is_part_of_the_text_key():
    track = {"name": "Night Shift", "display_artist": " A. Name "}

    assert track_artist(track) == "A. Name"
    assert song_key(track) == "text:night shift|a name"


def test_same_title_by_different_display_artists_gets_different_keys():
    first = {"title": "Home", "display_artist": "Artist A"}
    second = {"title": "Home", "display_artist": "Artist B"}

    assert all_song_keys(first) != all_song_keys(second)
    # An old key saved with a blank artist no longer blocks a named artist.
    assert "text:home|" not in all_song_keys(second)


def test_chart_match_requires_a_matching_artist_and_excludes_covers():
    other_artist = {"artist": "Other Artist", "rank": 1, "size": 10}
    matching_artist = {"artist": "Lead Artist", "rank": 2, "size": 10}
    chart = {"night shift": [other_artist, matching_artist]}
    track = {"title": "Night Shift (feat. Guest)", "display_artist": "Lead Artist & Guest"}

    score, hit = chart_score(track, chart)
    assert score > 0
    assert hit == matching_artist
    assert chart_score({**track, "display_artist": "Someone Else"}, chart) == (0.0, None)
    assert chart_score({**track, "title": "Night Shift - Cover"}, chart) == (0.0, None)


def test_library_track_requires_download_and_no_in_app_preview():
    track = {"download_url": "download"}
    assert is_library_track(track)
    assert not is_library_track({**track, "on_platform_audio_preview_link": "preview"})
    assert not is_library_track({})
