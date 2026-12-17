"""Offline story checks. No frame generation, network or publishing."""
import os
import pickle
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import art2 as art
import dad2
import son2
from openings import opening_for
from demo import FPS, SECONDS, _caption_layout, caption, encoder_args, scene_at
from stories import CATALOG, DURATION, MAX_DURATION, extend_story, generate_story, plan_next
from story_history import normalize_line, story_record


MOODS = ("love", "sad", "hype", "party", "unknown", "devotional")
BEATS = (0, 1.5, 3, 5.5)


def signature(story):
    ep = story.episode
    return (story.story_id, story.mood, story.opening, ep.father.cues, ep.son.cues,
            ep.lines, ep.lights, tuple(story.expressions_at(t) for t in BEATS))


class StoryChecks(unittest.TestCase):
    def test_music_extension_keeps_dialogue_and_adds_movement(self):
        for seconds in range(DURATION, MAX_DURATION + 1):
            args = encoder_args('unused.mp4', 1, silent=True, seconds=seconds)
            self.assertIn(f'anullsrc=r=44100:cl=stereo:d={seconds}', args)
            for mood in MOODS:
                for number in range(12):
                    original = generate_story(mood, number)
                    story = extend_story(original, seconds)
                    self.assertEqual(story.duration, seconds)
                    self.assertEqual(story.episode.lines, original.episode.lines)
                    record = story_record(story)
                    self.assertEqual(len(record["moves"]), 4)
                    self.assertEqual("extended_moves" in record, seconds > 8)
                    extended = record.pop("extended_moves", [])
                    self.assertEqual(record, story_record(original))
                    tracks = story.episode.father, story.episode.son
                    expected = []
                    for cue in range(8, seconds, 2):
                        self.assertTrue(any(cue in track.times for track in tracks))
                        # Sample settled poses after the centered crossfade.
                        expected.append("|".join(
                            next(iter(track.sample(cue + .25, centered=True))) for track in tracks
                        ))
                    self.assertEqual(extended, expected)
                    scene_at(seconds * FPS - 1, story=story)
                    with self.assertRaises(ValueError):
                        scene_at(seconds * FPS, story=story)

    def test_pose_transitions_center_on_story_beats(self):
        for mood in MOODS:
            for number in range(12):
                story = extend_story(generate_story(mood, number), 15)
                for actor, track in enumerate((story.episode.father, story.episode.son), 2):
                    for t, gesture in track.cues[1:]:
                        index = round(t * FPS)
                        pose = scene_at(index, story=story)[actor]
                        self.assertAlmostEqual(pose[gesture][0], .5)
                        self.assertEqual(pose[gesture][1], 0)
                        self.assertEqual(scene_at(index + 4, story=story)[actor][gesture][0], 1)
                        self.assertNotIn(gesture, scene_at(index - 4, story=story)[actor])

    def test_worker_transfer_and_playback_controls(self):
        for mood in MOODS:
            for number in range(12):
                original = generate_story(mood, number)
                story = pickle.loads(pickle.dumps(original))
                self.assertEqual(signature(original), signature(story))
                for index in range(SECONDS * FPS):
                    t, opening, dad, son, faces, lighting, lines = scene_at(index, story=story)
                    self.assertEqual(opening, story.opening)
                    self.assertEqual(lines, story.episode.lines)
                    self.assertEqual(faces, story.expressions_at(t))
                    self.assertTrue(0 <= lighting <= 1)
                    for moves in (dad, son):
                        self.assertAlmostEqual(sum(weight for weight, _ in moves.values()), 1)
                with self.assertRaises(ValueError):
                    scene_at(SECONDS * FPS, story=story)

    def test_all_combinations_are_distinct(self):
        for mood in MOODS:
            with self.subTest(mood=mood):
                stories = [generate_story(mood, i) for i in range(12)]
                self.assertEqual({s.mood for s in stories}, {mood})
                self.assertEqual(len({s.story_id for s in stories}), 12)
                # Different colors or IDs alone don't count as different scripts.
                scripts = {tuple((speaker, text) for _, _, speaker, text in s.episode.lines)
                           for s in stories}
                self.assertEqual(len(scripts), 12)

    def test_each_setup_has_a_distinct_hook(self):
        # Both endings share a setup. Compare setups the same way history does.
        seen = {}
        for mood, premises in CATALOG.items():
            for premise, setups, _ in premises:
                for index, setup in enumerate(setups):
                    with self.subTest(mood=mood, premise=premise, setup=index):
                        hook = normalize_line(setup[0][3])
                        self.assertTrue(hook)
                        self.assertNotIn(hook, seen, f"Hook {hook!r} reused from {seen.get(hook)}")
                        seen[hook] = (mood, premise, index)

    def test_caption_wrap_prefers_balanced_words(self):
        self.assertEqual(_caption_layout('WAIT...', 4), (36, ('WAIT...',)))
        wide = 'WOW WOW WOW WOW WOW WOW'
        self.assertEqual(_caption_layout(wide, 4), (25, ('WOW WOW WOW', 'WOW WOW WOW')))
        self.assertEqual(_caption_layout('W' * 24, 4), (25, ('W' * 12, 'W' * 12)))

    def test_caption_bounds_without_rendering(self):
        texts = {beat[3] for premises in CATALOG.values() for _, setups, endings in premises
                 for pair in setups + endings for beat in pair}
        texts.update(('W' * 24, 'WOW WOW WOW WOW WOW WOW', 'W' * 23 + ','))
        with patch.object(art, 'box') as box, patch.object(art, 'words') as words:
            for text in texts:
                for age in (0, .1, .2):
                    words.reset_mock()
                    caption(age, [(0, 1, 'SON', text)])
                    bx, by, right, bottom = box.call_args.args[0]
                    self.assertEqual(words.call_args_list[0].args[2:4], ('SON', 16))
                    for call in words.call_args_list[1:]:
                        x, y, row, size, _, _, stroke = call.args
                        font = art.face(round(size * art.z))
                        l, t, r, b = font.getbbox(row, anchor='mm', stroke_width=round(stroke * art.z))
                        self.assertGreaterEqual(size, 24)
                        self.assertGreaterEqual(x + l / art.z, 24, text)
                        self.assertLessEqual(x + r / art.z, 336, text)
                        self.assertLessEqual(y + b / art.z, 128, text)
                        self.assertTrue(x + l / art.z > right or y + t / art.z > bottom, text)

    def test_timeline_and_character_compatibility(self):
        for mood in MOODS:
            for i in range(12):
                with self.subTest(mood=mood, number=i):
                    story = generate_story(mood, i)
                    ep = story.episode
                    self.assertEqual(tuple(line[0] for line in ep.lines), BEATS)
                    for (start, end, who, text), limit in zip(ep.lines, (*BEATS[1:], 8)):
                        self.assertTrue(start < end <= limit)
                        self.assertIn(who, ("DAD", "SON"))
                        self.assertTrue(text.strip() and len(text) <= 24)
                        dad, son = story.expressions_at(start)
                        self.assertTrue(dad is None or dad in dad2.EXPRESSIONS)
                        self.assertTrue(son is None or son in son2.EXPRESSIONS)
                    for start, end in ep.lights:
                        self.assertTrue(0 <= start < end <= 8)
                    for track, actor in ((ep.father, dad2), (ep.son, son2)):
                        self.assertEqual(track.times[0], 0)
                        for start, move in track.cues:
                            self.assertIn(move, actor.MOVES)
                            self.assertTrue(0 <= start < 8)

    def test_openings_rotate_across_moods(self):
        previous = None
        for i in range(96):
            story = generate_story(MOODS[i % len(MOODS)], i)
            self.assertEqual(story.opening, opening_for(i))
            self.assertNotEqual(story.opening.palette, previous)
            previous = story.opening.palette

    def test_input_normalization(self):
        for mood in (None, "", " ", "unrecognized", 123, []):
            self.assertEqual(signature(generate_story(mood, 7)),
                             signature(generate_story("unknown", 7)))
        self.assertEqual(signature(generate_story("  LoVe  ", 7)),
                         signature(generate_story("love", 7)))
        for number in (-1, True, None, "2", 1.5):
            with self.assertRaises(ValueError):
                generate_story("party", number)
        for number in (-1, True, "2", 1.5):
            with self.assertRaises(ValueError):
                generate_story("party", 0, mood_index=number)

    def test_history_advances_dialogue_by_mood_and_styling_by_post(self):
        history = [{"song_mood": "party"}, {"song_mood": "sad"}]
        self.assertEqual(signature(plan_next("party", None)),
                         signature(generate_story("party", 0)))
        for index in range(1, 13):
            story = plan_next("party", history)
            self.assertEqual(story.story_id, generate_story("party", index).story_id)
            self.assertEqual(story.opening, opening_for(2 * index))
            self.assertEqual(signature(story), signature(plan_next("party", history)))
            history.extend([{"song_mood": "party"}, {"song_mood": "love"}])
        for bad_history in ({}, [None], "invalid"):
            with self.assertRaises(ValueError):
                plan_next("love", bad_history)

    def test_expression_boundary_times(self):
        story = generate_story("sad", 2)
        for t in (-.01, 8, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                story.expressions_at(t)
        for start, end in zip(BEATS, (*BEATS[1:], 8)):
            self.assertEqual(story.expressions_at(start), story.expressions_at(end-.001))

    def test_independent_of_python_hash_seed(self):
        code = ("from check_stories import MOODS, signature, generate_story; "
                "from hashlib import sha256; "
                "plans = [signature(generate_story(m, i)) for m in MOODS for i in range(12)]; "
                "print(sha256(repr(plans).encode()).hexdigest())")
        results = [subprocess.check_output(
            [sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parent,
            env=dict(os.environ, PYTHONHASHSEED=seed, PYTHONIOENCODING="utf-8"))
            for seed in ("42", "73")]
        self.assertEqual(*results)


if __name__ == "__main__":
    unittest.main()
