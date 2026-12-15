import unittest
from unittest.mock import patch

import reelbuilder as rb


class ClipSelectionTests(unittest.TestCase):
    def setUp(self):
        self.clips = [
            {"name": mood + "_a", "mood": mood, "file": mood + ".mp4"}
            for mood in ("sad", "love", "hype", "party")
        ]
        self.history = {"reels": []}
        for name, value in (("load_clips", {"clips": self.clips}),
                            ("load_history", self.history)):
            mock = patch.object(rb, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)

    def test_unknown_rotates_using_actual_post_history(self):
        self.history["reels"] = [{}, {"clip": "sad_a"}]
        for mood, expected in zip([None, "", "unknown", "invalid", "unknown"],
                                  ["love", "hype", "party", "sad", "love"]):
            result = rb.choose_clip({"song_mood": mood})
            self.assertEqual(result["asset_video"], expected + ".mp4")
            self.assertEqual(result["song_mood"], mood)
            self.history["reels"].append({"clip": result["clip"]["name"]})

    def test_matching_mood_takes_priority_and_rotates_variants(self):
        self.history["reels"].append({"clip": "love_a"})
        self.assertEqual(rb.choose_clip({"song_mood": "love"})["clip"]["name"], "love_a")
        self.clips.append({"name": "love_b", "mood": "love", "file": "b.mp4"})
        self.assertEqual(rb.choose_clip({"song_mood": "love"})["clip"]["name"], "love_b")

    def test_dedicated_unknown_clip_and_neutral_caption(self):
        self.clips.append({"name": "neutral", "mood": "unknown", "file": "n.mp4"})
        result = rb.generate_caption(rb.choose_clip({"song_mood": "unknown"}))
        self.assertEqual(result["asset_video"], "n.mp4")
        self.assertIn(result["caption_hook"], rb._CAPTION_HOOKS["unknown"])

    def test_fallback_uses_visual_hook_without_claiming_song_mood(self):
        self.history["reels"] = [{"clip": c["name"]} for c in self.clips[:3]]
        result = rb.generate_caption(rb.choose_clip({"song_mood": "unknown"}))
        self.assertIn(result["caption_hook"], rb._CAPTION_HOOKS["party"])
        self.assertNotIn("#sadsongs", rb._HASHTAG_POOL_ROTATE)
        self.assertNotIn("#partysongs", result["caption"])
        self.assertEqual(result["caption"].count("#"), 5)

    def test_empty_or_unsuitable_inventory(self):
        self.clips.clear()
        with self.assertRaisesRegex(ValueError, "at least one clip"):
            rb.choose_clip({})
        self.clips.append({"mood": "devotional"})
        with self.assertRaisesRegex(ValueError, "No suitable clips"):
            rb.choose_clip({})
