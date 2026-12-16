"""Data-only pipeline checks. Real rendering and network access are disabled."""
import json
from contextlib import ExitStack
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import call, patch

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
        self.replace('PUBLISH_REEL', True)
        self.replace('IG_USER_ID', 'test-account')
        self.replace('SELECTION_MODE', 'auto')
        self.history = {'reels': []}
        self.replace('load_history', lambda: self.history)
        self.save = stack.enter_context(patch.object(rb, 'save_history'))
        for name in ('snapshot_mature_reels', 'check_public_video_url', 'cleanup_drive'):
            self.replace(name, unchanged)
        self.replace('upload_to_drive', lambda state: {**state, 'video_public_url': 'mock'})
        self.get = stack.enter_context(patch.object(
            rb, 'graph_get', return_value={'status_code': 'FINISHED'}
        ))
        self.post = stack.enter_context(patch.object(rb, 'graph_post'))
        for mode, name in [('auto', 'select_music'), ('manual', 'resolve_manual_audio')]:
            self.replace(name, lambda state, chosen=mode: {
                **state, 'audio_id': chosen, 'song_mood': 'party',
                'audio_title': 'Test', 'audio_duration': 30.0, 'selection_mode': chosen,
            })

    def use_offline_story_planning(self):
        worker = rb.prepare_v2
        self.replace('prepare_v2', lambda state: worker(state, plan_only=True))

    def test_routes_without_rendering(self):
        self.use_offline_story_planning()
        for mode in ('manual', 'auto'):
            with self.subTest(mode=mode), patch.object(rb, 'SELECTION_MODE', mode):
                self.post.reset_mock()
                self.post.side_effect = [
                    {'id': 'test-container'}, {'id': 'test-reel'}, {'id': 'test-comment'},
                ]
                result = rb.build_graph().invoke({'output_video': 'unused.mp4'})
                self.assertEqual(result['status'], 'PUBLISHED')
                self.assertEqual(result['selection_mode'], mode)
                self.assertEqual(result['final_duration'], 8)
                self.assertTrue(result['caption'].startswith(result['caption_hook']))
                self.assertEqual(result['v2_story']['mood'], 'party')
                record = self.history['reels'][-1]
                self.assertEqual(record['reel_id'], 'test-reel')
                self.assertEqual(record['published_at'], result['published_at'])
                self.assertEqual(record['v2_story'], result['v2_story'])
                create, publish, comment = self.post.call_args_list
                self.assertEqual(create.args[0], '/test-account/media')
                self.assertEqual(publish, call('/test-account/media_publish', {'creation_id': 'test-container'}))
                self.assertEqual(comment, call('/test-reel/comments', {'message': result['first_comment']}))
                params = create.args[1]
                self.assertEqual(json.loads(params['audio_configuration'])['audio_id'], mode)
                self.assertLess(int(params['thumb_offset']), 8000)
        self.assertEqual(self.save.call_count, 2)

    def test_container_failure_stops_before_publish_and_record(self):
        self.use_offline_story_planning()
        self.post.return_value = {'id': 'test-container'}
        for status in ('ERROR', 'EXPIRED'):
            with self.subTest(status=status):
                self.post.reset_mock()
                self.get.reset_mock()
                self.get.return_value = {'status_code': status}
                with self.assertRaisesRegex(RuntimeError, 'Instagram container failed'):
                    rb.build_graph().invoke({'output_video': 'unused.mp4'})
                self.get.assert_called_once_with('/test-container', {'fields': 'status_code,status'})
                self.post.assert_called_once()
                self.assertEqual(self.post.call_args.args[0], '/test-account/media')
                self.save.assert_not_called()
                self.assertEqual(self.history['reels'], [])

    def test_publish_without_media_id_stops_before_comment_and_record(self):
        self.use_offline_story_planning()
        self.post.side_effect = [{'id': 'test-container'}, {}]
        with self.assertRaisesRegex(RuntimeError, 'Instagram did not return media ID'):
            rb.build_graph().invoke({'output_video': 'unused.mp4'})
        self.assertEqual(
            [request.args[0] for request in self.post.call_args_list],
            ['/test-account/media', '/test-account/media_publish'],
        )
        self.save.assert_not_called()
        self.assertEqual(self.history['reels'], [])

    def test_dry_run_creates_container_without_publishing_or_recording(self):
        self.use_offline_story_planning()
        self.replace('PUBLISH_REEL', False)
        self.post.return_value = {'id': 'test-container'}
        result = rb.build_graph().invoke({'output_video': 'unused.mp4'})
        self.assertEqual(result['status'], 'DRY_RUN')
        self.assertNotIn('media_id', result)
        self.post.assert_called_once()
        self.assertEqual(self.post.call_args.args[0], '/test-account/media')
        self.save.assert_not_called()
        self.assertEqual(self.history['reels'], [])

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
