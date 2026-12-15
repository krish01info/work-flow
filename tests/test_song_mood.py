import unittest

from reelbuilder import _song_mood


class SongMoodTests(unittest.TestCase):
    def test_specific_title_overrides_genre(self):
        self.assertEqual(_song_mood({"title": "Dil Toot Jala"}, {"genres": ["Dance"]}), "sad")
        self.assertEqual(_song_mood({"title": "Chhath Awela"}, {"genres": ["Dance"]}), "devotional")
        self.assertEqual(_song_mood({"title": "Heartbreak", "_lastfm": {"tags": ["Bhakti"]}}), "devotional")

    def test_title_boundaries_and_native_script(self):
        for title, expected in [
            ("Dil-Toot", "sad"), ("प्यार", "love"), ("दिल टूटा", "sad"),
            ("भजन", "devotional"), ("Gym-Workout", "hype"), ("Miss That Party", "party"),
            ("Lovely", "unknown"), ("Piyawa Hamar", "unknown"),
        ]:
            with self.subTest(title=title):
                self.assertEqual(_song_mood({"name": title}), expected)

    def test_metadata_normalization(self):
        self.assertEqual(_song_mood({"_lastfm": {"tags": " Romantic "}}), "love")
        self.assertEqual(_song_mood({}, {"genres": [None, " Dance-Pop "]}), "party")
        self.assertEqual(_song_mood({"title": None, "_lastfm": {"tags": [None, {}]}}), "unknown")

    def test_ambiguous_labels_do_not_force_a_mood(self):
        tags = ["indie", "chill", "lo-fi", "slowed", "Bhojpuri", "folk"]
        self.assertEqual(_song_mood({"_lastfm": {"tags": tags}}), "unknown")
        self.assertEqual(_song_mood({"title": "Ishq", "_lastfm": {"tags": tags}}), "love")
