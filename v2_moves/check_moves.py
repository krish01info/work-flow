"""Offline checks with drawing disabled. Run python v2_moves/check_moves.py."""
import unittest
from unittest.mock import Mock, patch
from contextlib import ExitStack
from demo import FPS, SECONDS, _room_time, next_video_number, playback_scene_at, scene_at
from episodes import EPISODES
from moves import Track
from openings import (
    LOCATIONS, PALETTES, SHOTS, camera_crop, illumination, movement_focus, opening_for, tint_table,
)
from stories import CATALOG, MAX_DURATION, extend_story, generate_story
import art2
import dad2
import son2
import room2


class MovementChecks(unittest.TestCase):
    def test_story_loop_returns_to_opening_without_restarting_captions(self):
        def crop(scene):
            t, opening, dad, _, _, power, _, weight = scene
            focus, anchor = movement_focus(dad.get('tap', (0,))[0], dad.get('freeze', (0,))[0])
            return camera_crop(opening.shot, t, 1080, 1920, focus, power, anchor, weight)

        stories = [generate_story(mood, i) for mood in CATALOG for i in range(12)]
        for base in stories:
            for seconds in range(SECONDS, MAX_DURATION + 1):
                story = extend_story(base, seconds)
                start = playback_scene_at(0, story=story)
                end = story.duration * FPS
                cutoff = end - FPS // 2
                self.assertEqual(playback_scene_at(cutoff, story=story),
                                 (*scene_at(cutoff, story=story), 0))
                previous = 0
                for index in range(cutoff + 1, end):
                    scene = playback_scene_at(index, story=story)
                    self.assertEqual(scene[0], index / FPS)
                    self.assertEqual(scene[6], story.episode.lines)
                    self.assertTrue(previous < scene[7] < 1)
                    previous = scene[7]
                    for pose in scene[2:4]:
                        self.assertAlmostEqual(sum(w for w, _ in pose.values()), 1)
                        self.assertTrue(all(0 <= w <= 1 and age >= 0 for w, age in pose.values()))
                for pose, initial in zip(scene[2:4], start[2:4]):
                    weight, age = pose[next(iter(initial))]
                    self.assertGreater(weight, .98)
                    self.assertLess(age, .12)
                self.assertEqual(scene[4], start[4])
                self.assertAlmostEqual(scene[5], start[5], delta=.02)
                for a, b in zip(crop(scene), crop(start)):
                    self.assertLess(abs(a - b), 16)

    def test_party_lights_wrap_in_dark_gap_and_demo_keeps_its_own_ending(self):
        story = generate_story('party', 0)
        self.assertEqual(_room_time(0, story), 0)
        self.assertAlmostEqual(_room_time(story.duration - 1 / FPS, story), -1 / FPS)
        shifted = next(i for i in range(story.duration * FPS) if _room_time(i / FPS, story) < 0)
        for index in (shifted - 1, shifted):
            self.assertEqual(playback_scene_at(index, story=story)[5], 0)
        for end in range(1, len(EPISODES) + 1):
            last = end * SECONDS * FPS - 1
            self.assertEqual(playback_scene_at(last), (*scene_at(last), 0))

    def test_crossfade(self):
        track = Track(dad2.MOVES, [(0, 'idle'), (1, 'tap')], fade=.25)
        self.assertEqual(track.sample(.5), {'idle': (1, .5)})
        self.assertEqual(track.sample(1.125), {'idle': (.5, 1.125), 'tap': (.5, .125)})
        self.assertEqual(track.sample(1.25), {'tap': (1, .25)})

    def test_camera_follows_freeze_and_tap_without_a_zoom_dip(self):
        for first, second in (('freeze', 'tap'), ('tap', 'freeze')):
            track = Track(dad2.MOVES, [(0, first), (5.5, second)])
            tops = []
            for index in range(165, 174):
                t = index / FPS
                pose = track.sample(t)
                focus, anchor = movement_focus(
                    pose.get('tap', (0,))[0], pose.get('freeze', (0,))[0],
                )
                _, top, _, bottom = camera_crop('wide', t, 1080, 1920, focus, focus_y=anchor)
                self.assertAlmostEqual(bottom - top, 1920 / 1.14)
                tops.append(top)
            self.assertEqual(tops, sorted(tops, reverse=first == 'tap'))
            travel = abs(tops[-1] - tops[0])
            self.assertAlmostEqual(travel, (1920 - 1920 / 1.14) * (.67 - .36))
            # At 30 fps, no single frame should cover a quarter of the full pan.
            self.assertLess(max(abs(b - a) for a, b in zip(tops, tops[1:])), travel / 4)

    def test_bad_cues(self):
        for cues in [[], [(1, 'tap')], [(0, 'fly')], [(0, 'idle'), (0, 'tap')]]:
            with self.subTest(cues=cues), self.assertRaises(ValueError):
                Track(dad2.MOVES, cues)

    def test_existing_cues_and_all_moves_blend(self):
        for actor, library in [('father', dad2.MOVES), ('son', son2.MOVES)]:
            seen = set()
            tracks = [getattr(episode, actor) for episode in EPISODES]
            tracks.append(Track(library, list(enumerate(sorted(library)))))
            for track in tracks:
                for f in range(max(8,len(library))*FPS):
                    sample = track.sample(f/FPS)
                    self.assertAlmostEqual(sum(w for w, _ in sample.values()), 1)
                    for name, (w, age) in sample.items():
                        self.assertTrue(0 <= w <= 1 and age >= 0)
                        if w == 1:
                            seen.add(name)
            self.assertEqual(seen, library)

    def test_movements_and_expression_overrides(self):
        for module, draw in ((dad2, dad2.dad), (son2, son2.son)):
            self.assertGreaterEqual(len(module.MOVES), 21)
            self.assertGreaterEqual(len(module.EXPRESSIONS), 10)
            with ExitStack() as stack:
                for name in ('line','poly','box','e','joint','path'):
                    stack.enter_context(patch.object(module, name, lambda *args, **kw: None))
                def layer(callback, *args, **kw):
                    callback()
                stack.enter_context(patch.object(module, 'layer', layer))
                with self.assertRaises(ValueError):
                    draw(0, {}, 'invalid')
                for name in module.MOVES:
                    for expression in (None, *module.EXPRESSIONS):
                        draw(.37, {name: (1, .37)}, expression)
                    for other in module.MOVES - {name}:
                        draw(1.25, {name: (.45, 1.25), other: (.55, .12)})

    def test_rotation_and_crop(self):
        self.assertEqual(set(LOCATIONS), room2.ENVIRONMENTS)
        self.assertEqual(len(LOCATIONS), 8)
        sequence = [opening_for(i) for i in range(480)]
        self.assertEqual(sequence, [opening_for(i) for i in range(480)])
        for previous, current in zip(sequence, sequence[1:]):
            self.assertNotEqual(previous.palette, current.palette)
            self.assertNotEqual(previous.location, current.location)
            self.assertNotEqual(previous.shot, current.shot)
        self.assertEqual(len({tuple(tint_table(k)) for k in PALETTES}), 12)
        for k in PALETTES:
            lut = tint_table(k)
            for start in (0,256,512):
                channel = lut[start:start+256]
                self.assertEqual(channel, sorted(channel))
                self.assertEqual((channel[0], channel[-1]), (0, 255))
        for shot in SHOTS:
            for t in (0,.6,1,2):
                x,y,r,b = camera_crop(shot,t,1440,2560,1,1)
                self.assertTrue(0 <= x < r <= 1440 and 0 <= y < b <= 2560)
                self.assertAlmostEqual((r-x)/(b-y),9/16)
        for item in sequence[:12]:
            self.assertTrue(0 <= illumination(item.lighting, .4, 1) <= 1)
        for number in (-1, None, True, 1.4):
            with self.assertRaises(ValueError):
                opening_for(number)

    def test_retry_and_next_post(self):
        history = Mock()
        history.read_text.return_value = '{"reels":[{}]}'
        first = opening_for(next_video_number(history))
        self.assertEqual(first, opening_for(next_video_number(history)))
        history.read_text.return_value = '{"reels":[{},{}]}'
        self.assertNotEqual(first.palette, opening_for(next_video_number(history)).palette)
        history.read_text.return_value = '{"reels":null}'
        with self.assertRaises(ValueError):
            next_video_number(history)

    def test_room_cache_without_pixels(self):
        with ExitStack() as stack:
            surface = Mock(size=(1440,2560))
            stack.enter_context(patch.object(art2,'im',surface))
            stack.enter_context(patch.object(room2,'_cache',None))
            for name in ('grad','glow','e','box','poly','line'):
                stack.enter_context(patch.object(room2,name,lambda *args,**kw: None))
            for environment in LOCATIONS:
                for palette in ('lagoon','lagoon','peach'):
                    room2.room(0,environment=environment,palette=palette)
            self.assertEqual(surface.point.call_count, 2*len(LOCATIONS))
            with self.assertRaises(ValueError):
                room2.room(0,environment='missing')


if __name__ == '__main__':
    unittest.main()
