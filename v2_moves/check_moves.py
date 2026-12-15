"""Offline checks with drawing disabled. Run python v2_moves/check_moves.py."""
import unittest
from unittest.mock import Mock, patch
from contextlib import ExitStack
from demo import FPS, next_video_number
from episodes import EPISODES
from moves import Track
from openings import LOCATIONS, PALETTES, SHOTS, camera_crop, opening_for, tint_table, illumination
import art2
import dad2
import son2
import room2


class MovementChecks(unittest.TestCase):
    def test_crossfade(self):
        track = Track(dad2.MOVES, [(0, 'idle'), (1, 'tap')], fade=.25)
        self.assertEqual(track.sample(.5), {'idle': (1, .5)})
        self.assertEqual(track.sample(1.125), {'idle': (.5, 1.125), 'tap': (.5, .125)})
        self.assertEqual(track.sample(1.25), {'tap': (1, .25)})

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
