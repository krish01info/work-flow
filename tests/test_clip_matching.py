import pytest

from song_metadata import clean_song_title, match_tokens, primary_artist
from song_selection import (
    clip_search_query,
    international_hits,
    is_seasonal,
    judge_clip,
    pick_clip,
)


def clip(title, seconds, audio_id="1"):
    return {"id": audio_id, "title": title, "duration_in_ms": int(seconds * 1000)}


def test_match_tokens_fold_accents_styles_and_apostrophes():
    assert match_tokens("Choosin’ Texas • Ella-Langley") == ["choosin", "texas", "ella", "langley"]
    assert match_tokens("WILLØ Beyoncé") == ["willø", "beyonce"]
    assert match_tokens("𝗖𝗛𝗨𝗥𝗔𝗜 snake_case") == ["churai", "snake", "case"]


@pytest.mark.parametrize("title, cleaned", [
    ("Don't You (Forget About Me)", "Don't You (Forget About Me)"),
    ("So Easy (To Fall In Love)", "So Easy (To Fall In Love)"),
    ("Mr. Brightside (2011 Remaster)", "Mr. Brightside"),
    ("All Too Well (Taylor's Version)", "All Too Well"),
    ("Song [From \"Some Film\"]", "Song"),
    ("Song (with Someone)", "Song"),
    ("Song (Live at Wembley)", "Song"),
])
def test_clean_title_keeps_bracketed_names_and_drops_notes(title, cleaned):
    assert clean_song_title(title) == cleaned


def test_already_posted_clip_is_skipped_for_an_unused_one():
    clips = [clip("Song - Artist", 15, "123"), clip("Song - Artist", 20, "456")]
    best, verdicts = pick_clip(clips, "Song", "Artist", {"meta:123"})
    assert best["id"] == "456"
    assert verdicts[0][1:] == (None, "already posted")


def test_clean_title_and_primary_artist():
    assert clean_song_title("VOGUE (feat. Tame Impala & FKA twigs)") == "VOGUE"
    assert clean_song_title("Song - Remastered 2011") == "Song"
    assert clean_song_title("Halo ft. Someone") == "Halo"
    assert primary_artist("KAROL G, Judeline & rusowsky") == "KAROL G"
    assert primary_artist("Drake feat. Future") == "Drake"
    assert clip_search_query("VOGUE (feat. Tame Impala)", "Don Toliver") == "VOGUE Don Toliver"


@pytest.mark.parametrize("song, artist, title, seconds, expected", [
    ("Choosin' Texas", "Ella Langley", "Choosin Texas -Ella Langley", 9.3, (0, "clean title")),
    ("BbY WOW", "KAROL G, Judeline & rusowsky", "BbY WOW KAROL G, Judeline, rusowsky", 18.2,
     (0, "clean title")),
    ("BbY WOW", "KAROL G, Judeline & rusowsky", "Karol G - BbY WOW feat Judeline", 18.2,
     (1, "title with collaborators")),
    ("In A Minute", "Lil Baby", "In a minute- lil baby", 22.9, (0, "clean title")),
    ("VOGUE (feat. Tame Impala)", "Don Toliver", "Don Toliver . Vogue official", 20,
     (2, "title with extra words")),
    ("Janice STFU", "Drake", "Drake - Janice STFU Remix", 27.4, (None, "labelled 'remix'")),
    ("Janice STFU", "Drake", "Janice STFU Drake sped up", 20, (None, "labelled 'sped up'")),
    ("Live Forever", "Oasis", "Oasis - Live Forever", 20, (0, "clean title")),
    ("Freestyle", "Lil Baby", "Flute Freestyle to 99 by Future", 20, (None, "artist not in title")),
    ("Choosin' Texas", "Ella Langley", "Evan Riley • Ella Langley’s - Choosin Texas", 20,
     (None, "artist not in title")),
    ("Janice STFU", "Drake", "Drake vibes", 20, (None, "song name not in title")),
    # Song and artist must be credited separately.
    ("Bad Company", "Bad Company", "Bad Company", 15, (None, "artist not in title")),
    ("Bad Company", "Bad Company", "Bad Company - Bad Company", 15, (0, "clean title")),
    # A label inside the song name is fine; another copy of it is a version.
    ("Live Forever", "Oasis", "Oasis Live Forever Live", 20, (None, "labelled 'live'")),
    ("Live Forever", "Oasis", "Live Oasis Live Forever", 20, (None, "labelled 'live'")),
    ("Janice STFU", "Drake", "Janice STFU Drake", 297.9, (None, "length 297.9s outside 8-30s")),
])
def test_judge_clip(song, artist, title, seconds, expected):
    assert judge_clip(clip(title, seconds), song, artist) == expected


@pytest.mark.parametrize("seconds, ok", [(7.999, False), (8.0, True), (30.0, True), (30.001, False)])
def test_length_edges(seconds, ok):
    quality, _ = judge_clip(clip("Song - Artist", seconds), "Song", "Artist")
    assert (quality is not None) is ok


def test_clip_without_id_or_length_is_rejected():
    assert judge_clip({"title": "Song Artist", "duration_in_ms": 10000}, "Song", "Artist")[0] is None
    assert judge_clip({"id": "1", "title": "Song Artist"}, "Song", "Artist") == (None, "no length")


def test_pick_prefers_clean_title_then_length_near_15s():
    clips = [clip("Song Artist live", 15, "a"), clip("Song Artist official", 15, "b"),
             clip("Song - Artist", 25, "c"), clip("Artist - Song", 14, "d")]
    best, verdicts = pick_clip(clips, "Song", "Artist")
    assert best["id"] == "d"
    assert [v[1] for v in verdicts] == [None, 2, 0, 0]


def test_pick_returns_none_when_nothing_qualifies():
    best, verdicts = pick_clip([clip("Other thing", 15)], "Song", "Artist")
    assert best is None and verdicts[0][1] is None


def test_seasonal_songs():
    assert is_seasonal("All I Want for Christmas Is You")
    assert is_seasonal("Jingle Bell Rock")
    assert is_seasonal("Anything", ["Holiday", "Pop"])
    for title in ("Mistletoe", "Snowman", "Sleigh Ride", "Let It Snow! Let It Snow! Let It Snow!",
                  "Rudolph the Red-Nosed Reindeer", "Feliz Navidad", "Santa Tell Me"):
        assert is_seasonal(title), title
    assert not is_seasonal("Winter Song")
    assert not is_seasonal("Let It Go")
    assert not is_seasonal("Snow")


def _chart(*rows):
    return [{"name": n, "artistName": a, "genres": [{"name": g} for g in gs]} for n, a, gs in rows]


def test_international_hits_order_dedupe_seasonal_and_used():
    charts = {
        "us": _chart(("Song A", "Artist A", []), ("Jingle Bell Rock", "Bobby", []),
                     ("Song C", "Artist C", [])),
        "gb": _chart(("Song B", "Artist B", []), ("Song A (feat. X)", "Artist A", []),
                     ("Song D", "Artist D", ["Holiday"])),
    }
    used = {"text:song c|artist c"}
    hits = international_hits(charts, used)
    assert [(h["name"], h["country"], h["rank"]) for h in hits] == [
        ("Song A", "us", 1), ("Song B", "gb", 1)]


@pytest.mark.parametrize("used", [
    "text:song a|artist a",          # published under the plain title
    "text:song a feat x|artist a",   # published under the featured title
])
def test_published_song_is_skipped_under_any_chart_spelling(used):
    charts = {"us": _chart(("Song A (feat. X)", "Artist A", []), ("Song B", "Artist B", [])),
              "gb": _chart(("Song A", "Artist A", []))}
    assert [h["name"] for h in international_hits(charts, {used})] == ["Song B"]


def test_published_song_with_collaborator_credit_is_skipped():
    charts = {"us": _chart(("BbY WOW", "KAROL G, Judeline & rusowsky", []))}
    assert international_hits(charts, {"text:bby wow|karol g"}) == []


def test_holiday_tag_in_any_country_skips_the_song_everywhere():
    charts = {"gb": _chart(("Quiet Night Song", "Singer", ["Music"]), ("Pop Hit", "Star", ["Pop"])),
              "us": _chart(("Quiet Night Song", "Singer", ["Holiday", "Music"]))}
    assert [h["name"] for h in international_hits(charts)] == ["Pop Hit"]


def test_international_hits_skip_malformed_rows():
    charts = {"us": [None, {"name": "", "artistName": "X"}, {"name": "Ok", "artistName": "Y"}]}
    assert [h["name"] for h in international_hits(charts)] == ["Ok"]
