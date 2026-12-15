"""Offline history checks. No rendering or file writes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from stories import generate_story, plan_next
from story_history import story_record


MOODS = ("love", "sad", "hype", "party", "devotional", "unknown")


def published(story):
    return {"song_mood": story.mood, "v2_story": story_record(story)}


def schedule(moods):
    reels = []
    for mood in moods:
        reels.append(published(plan_next(mood, reels)))
    return [r["v2_story"] for r in reels]


class RepetitionChecks(unittest.TestCase):
    def assert_new_opening(self, before, after):
        for key in ("premise", "palette", "location", "shot"):
            self.assertNotEqual(before[key], after[key], key)
        for key in ("lines", "moves"):
            self.assertNotEqual(before[key][0], after[key][0], key)

    def test_exhaustion_and_reuse(self):
        for mood in MOODS:
            with self.subTest(mood=mood):
                records = schedule([mood] * 36)
                catalog = {generate_story(mood, i).story_id for i in range(12)}
                self.assertEqual({s["story_id"] for s in records[:12]}, catalog)
                self.assertEqual(len({tuple(s["lines"]) for s in records[:12]}), 12)
                self.assertTrue(all(s["story_id"] in catalog for s in records[12:]))
                for before, after in zip(records, records[1:]):
                    self.assertNotEqual(before["story_id"], after["story_id"])
                    self.assertNotEqual(before["palette"], after["palette"])

    def test_mixed_moods_preserve_catalogs(self):
        records = schedule(MOODS * 12)
        self.assertEqual([s["mood"] for s in records], list(MOODS) * 12)
        self.assertEqual(len({s["story_id"] for s in records}), 72)
        for before, after in zip(records, records[1:]):
            for key in ("palette", "shot", "location"):
                self.assertNotEqual(before[key], after[key])

    def test_last_unused_script_beats_avoidable_reuse(self):
        # Only the unused ending shares the most recent setup. Prefer it to
        # repeating an entire script and still rotate the visual treatment.
        history = [published(generate_story("party", i)) for i in range(1, 12) if i != 6]
        history.append(published(generate_story("party", 6)))
        chosen = story_record(plan_next("party", history))
        self.assertEqual(chosen["story_id"], generate_story("party", 0).story_id)
        for key in ("palette", "location", "shot"):
            self.assertNotEqual(chosen[key], history[-1]["v2_story"][key])

    def test_actual_last_record_overrides_ordinal(self):
        # Simulate a re-ordered or imported post matching the default next choice.
        for mood in MOODS:
            with self.subTest(mood=mood):
                recent = published(generate_story(mood, 1))
                self.assert_new_opening(recent["v2_story"], story_record(plan_next(mood, [recent])))

    def test_near_duplicate_action_across_moods(self):
        # Both stories start with Dad listening and Son clutching the phone.
        previous = published(generate_story("love", 2))
        self.assertEqual(previous["v2_story"]["moves"][0],
                         story_record(generate_story("sad", 0))["moves"][0])
        following = story_record(plan_next("sad", [previous]))
        self.assert_new_opening(previous["v2_story"], following)

    def test_last_unused_script_can_change_its_first_gesture(self):
        target = generate_story('love', 2)
        history = [published(generate_story('love', i)) for i in range(12) if i != 2]
        history.append(published(generate_story('sad', 0)))
        chosen = story_record(plan_next('love', history))
        self.assertEqual(chosen['story_id'], target.story_id)
        self.assertNotEqual(chosen['moves'][0], history[-1]['v2_story']['moves'][0])
        self.assertEqual(chosen['moves'][1:], story_record(target)['moves'][1:])

    def test_visual_windows_and_returning_scripts(self):
        last_seen = {}
        records = schedule(['party'] * 48)
        for i, record in enumerate(records):
            for field, window in [('location', 4), ('palette', 6), ('shot', 2), ('lighting', 1)]:
                self.assertNotIn(record[field], [s[field] for s in records[max(0,i-window):i]])
                previous = last_seen.get(record['story_id'])
                if previous:
                    self.assertNotEqual(record[field], previous[field])
            last_seen[record['story_id']] = record

    def test_legacy_and_malformed_metadata(self):
        legacy = [{"song_mood": "love"}, {"song_mood": "party"}]
        baseline = story_record(plan_next("love", legacy))
        for bad in (None, [], "bad", {}, {"story_id": [], "lines": [None, {}],
                                        "palette": 5, "moves": [[]], "shot": {}}):
            records = [legacy[0], dict(legacy[1], v2_story=bad)]
            self.assertEqual(story_record(plan_next("love", records)), baseline)

    def test_partial_metadata_retains_valid_opening_fields(self):
        base = story_record(generate_story("party", 1))
        partial = {"story_id": None, "palette": base["palette"],
                   "lines": [base["lines"][0].upper() + "!?", None]}
        chosen = story_record(plan_next("party", [{"song_mood": "party", "v2_story": partial}]))
        self.assertNotEqual(chosen["lines"][0], base["lines"][0])
        self.assertNotEqual(chosen["palette"], base["palette"])

    def test_json_retry_does_not_mutate_history(self):
        history = [{"song_mood": "love"}]
        for mood in MOODS:
            history.append(published(plan_next(mood, history)))
        saved = json.dumps(history, sort_keys=True)
        result = published(plan_next("party", history))
        self.assertEqual(saved, json.dumps(history, sort_keys=True))
        self.assertEqual(result, published(plan_next("party", json.loads(saved))))

    def test_determinism_in_separate_processes(self):
        program = ("from check_repetition import schedule, MOODS, json; "
                   "from hashlib import sha256; "
                   "data = json.dumps(schedule(MOODS * 13), sort_keys=True); "
                   "print(sha256(data.encode()).hexdigest())")
        digests = [subprocess.check_output(
            [sys.executable, "-B", "-c", program], cwd=Path(__file__).resolve().parent,
            env=dict(os.environ, PYTHONHASHSEED=seed)) for seed in ("1", "95")]
        self.assertEqual(*digests)


if __name__ == "__main__":
    unittest.main()
