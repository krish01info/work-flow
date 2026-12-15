"""Data-only pipeline checks. Real rendering and network access are disabled."""
import json
from contextlib import ExitStack
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'v2_moves')]
with patch('dotenv.load_dotenv', return_value=False):
    import reelbuilder as rb
import production
import demo


def unchanged(state):
    return state


class PipelineChecks(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.replace = lambda name, value: stack.enter_context(patch.object(rb, name, value))
        stack.enter_context(patch('requests.sessions.Session.request', side_effect=AssertionError('network')))
        stack.enter_context(patch.object(production, 'encode', side_effect=AssertionError('render')))
        self.replace('REEL_RENDERER', 'v2')
        self.replace('PUBLISH_REEL', False)
        self.history = {'reels': []}
        self.replace('load_history', lambda: self.history)
        self.save = stack.enter_context(patch.object(rb, 'save_history'))
        for name in ('snapshot_mature_reels', 'check_public_video_url', 'wait_for_container',
                     'post_first_comment', 'cleanup_drive'):
            self.replace(name, unchanged)
        self.replace('upload_to_drive', lambda state: {**state, 'video_public_url': 'mock'})
        self.replace('publish_reel', lambda state: {**state, 'media_id': 'offline-test'})
        self.post = stack.enter_context(patch.object(rb, 'graph_post', return_value={'id': 'mock'}))
        for mode, name in [('auto', 'select_music'), ('manual', 'resolve_manual_audio')]:
            self.replace(name, lambda state, chosen=mode: {
                **state, 'audio_id': chosen, 'song_mood': 'party',
                'audio_title': 'Test', 'audio_duration': 30.0, 'selection_mode': chosen,
            })

    def test_routes_without_rendering(self):
        worker = rb.prepare_v2
        self.replace('prepare_v2', lambda state: worker(state, plan_only=True))
        for mode in ('manual', 'auto'):
            with self.subTest(mode=mode), patch.object(rb, 'SELECTION_MODE', mode):
                result = rb.build_graph().invoke({'output_video': 'unused.mp4'})
                self.assertEqual(result['selection_mode'], mode)
                self.assertEqual(result['final_duration'], 8)
                self.assertTrue(result['caption'].startswith(result['caption_hook']))
                self.assertEqual(result['v2_story']['mood'], 'party')
                self.assertEqual(self.history['reels'][-1]['v2_story'], result['v2_story'])
                params = self.post.call_args.args[1]
                self.assertEqual(json.loads(params['audio_configuration'])['audio_id'], mode)
                self.assertLess(int(params['thumb_offset']), 8000)

    def test_worker_failure_stops_before_upload(self):
        with patch.object(rb, 'upload_to_drive') as upload, patch.object(
            rb.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'worker')
        ) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                rb.build_graph().invoke({'output_video': 'unused.mp4'})
            self.assertIn('--render-to', run.call_args.args[0])
            upload.assert_not_called()
            self.post.assert_not_called()
            self.save.assert_not_called()

    def test_legacy_routing_and_invalid_settings(self):
        self.replace('REEL_RENDERER', 'clips')
        nodes = rb.build_graph().nodes
        self.assertIn('build_video', nodes)
        self.assertNotIn('prepare_v2', nodes)
        self.replace('REEL_RENDERER', 'typo')
        with self.assertRaises(ValueError):
            rb.build_graph()

    def test_publishing_audio_and_file_validation(self):
        args = demo.encoder_args('test.mp4', 1, silent=True)
        self.assertIn('anullsrc=r=44100:cl=stereo:d=8', args)
        self.assertNotIn('beat.wav', ' '.join(args))
        video = dict(codec_type='video', codec_name='h264', pix_fmt='yuv420p', width=1080,
                     height=1920, nb_read_frames='240', avg_frame_rate='30/1', duration='8')
        audio = dict(codec_type='audio', codec_name='aac', duration='8')
        with patch.object(production.subprocess, 'run') as probe:
            probe.return_value.stdout = json.dumps({'streams': [video, audio]})
            production.verify_output('unused')
            for streams in ([video], [dict(video, nb_read_frames='239'), audio], []):
                probe.return_value.stdout = json.dumps({'streams': streams})
                with self.assertRaises(RuntimeError):
                    production.verify_output('unused')

    def test_unattended_planning(self):
        # Real history may start halfway through a rotation. Only the empty
        # fixture is expected to exhaust all 72 scripts in exactly 72 posts.
        reels = []
        start = time.perf_counter()
        for mood in ['party', 'hype', 'sad', 'love', 'unknown', 'devotional'] * 12:
            data = production.prepare(mood, reels)
            if reels:
                self.assertNotEqual(reels[-1]['v2_story']['palette'], data['v2_story']['palette'])
            reels.append({'song_mood': mood, 'v2_story': data['v2_story']})
        self.assertEqual(len({r['v2_story']['story_id'] for r in reels}), 72)
        print(f'72 offline plans and cue checks in {time.perf_counter()-start:.3f}s')


if __name__ == '__main__':
    unittest.main()
