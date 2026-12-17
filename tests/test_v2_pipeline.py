"""Data-only pipeline checks. Real rendering and network access are disabled."""
import io
import json
from contextlib import ExitStack
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'v2_moves')]
with patch('dotenv.load_dotenv', return_value=False):
    import reelbuilder as rb
import production
import demo
from stories import generate_story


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
        self.replace('REEL_MAX_DURATION', 15.0)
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
                self.assertEqual(result['final_duration'], 15)
                self.assertTrue(result['caption'].startswith(result['caption_hook']))
                self.assertEqual(result['v2_story']['mood'], 'party')
                record = self.history['reels'][-1]
                self.assertEqual(record['reel_id'], 'test-reel')
                self.assertEqual(record['published_at'], result['published_at'])
                self.assertEqual(record['v2_story'], result['v2_story'])
                self.assertEqual(record['video_duration_s'], 15)
                create, publish, comment = self.post.call_args_list
                self.assertEqual(create.args[0], '/test-account/media')
                self.assertEqual(publish, call('/test-account/media_publish', {'creation_id': 'test-container'}))
                self.assertEqual(comment, call('/test-reel/comments', {'message': result['first_comment']}))
                params = create.args[1]
                self.assertEqual(json.loads(params['audio_configuration']), {
                    'audio_id': mode, 'audio_volume': 100, 'video_volume': 100,
                })
                self.assertLess(int(params['thumb_offset']), result['final_duration'] * 1000)
        self.assertEqual(self.save.call_count, 2)

    def test_v2_duration_uses_whole_seconds_within_track_and_cap(self):
        cases = ((30, 60, 15), (30, 12.9, 12), (11.99, 15, 11),
                 (30, 8, 8), (8, 15, 8), (7.99, 15, 8))
        for duration, cap, expected in cases:
            with self.subTest(duration=duration, cap=cap), patch.object(rb, 'REEL_MAX_DURATION', cap):
                with patch.object(rb.subprocess, 'run') as run, patch('builtins.print') as log:
                    run.return_value.stdout = json.dumps({'v2_story': {'mood': 'love'}, 'final_duration': expected})
                    rb.prepare_v2({'audio_duration': duration}, plan_only=True)
                    command = run.call_args.args[0]
                    self.assertEqual(command[command.index('--seconds') + 1], str(expected))
                    self.assertNotIn('--render-to', command)
                    if duration < 8:
                        self.assertIn('WARNING', log.call_args.args[0])
                    elif expected > 8:
                        self.assertIn('unverified', log.call_args.args[0])

    def test_invalid_v2_durations_stop_before_worker(self):
        with patch.object(rb.subprocess, 'run') as run:
            for value in (None, True, 'bad', 0, -1, float('inf'), float('nan')):
                with self.subTest(audio=value), self.assertRaisesRegex(ValueError, 'audio_duration'):
                    rb.prepare_v2({'audio_duration': value}, plan_only=True)
                with self.subTest(cap=value), patch.object(rb, 'REEL_MAX_DURATION', value):
                    with self.assertRaisesRegex(ValueError, 'REEL_MAX_DURATION'):
                        rb.prepare_v2({'audio_duration': 30}, plan_only=True)
            with patch.object(rb, 'REEL_MAX_DURATION', 7.99), self.assertRaisesRegex(ValueError, 'at least 8'):
                rb.prepare_v2({'audio_duration': 30}, plan_only=True)
            run.assert_not_called()

    def test_worker_duration_mismatch_stops_before_upload(self):
        with patch.object(rb, 'upload_to_drive') as upload, patch.object(rb.subprocess, 'run') as run:
            run.return_value.stdout = json.dumps({'v2_story': {'mood': 'party'}, 'final_duration': 8})
            with self.assertRaisesRegex(RuntimeError, 'expected a 15s story'):
                rb.build_graph().invoke({'output_video': 'unused.mp4'})
            command = run.call_args.args[0]
            self.assertEqual(command[command.index('--seconds') + 1], '15')
            self.assertIn('--render-to', command)
            upload.assert_not_called()
            self.post.assert_not_called()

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
                self.get.assert_called_once_with(
                    '/test-container', {'fields': 'status_code,status'}, timeout=60.0)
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

    def test_visual_quality_allows_clean_video_and_held_pose(self):
        story = generate_story('party', 2)
        self.assertIn('freeze_dance_rules', story.story_id)
        for track in (story.episode.father, story.episode.son):
            self.assertIn((3.0, 'freeze'), track.cues)
        with patch.object(production.subprocess, 'run') as scan, patch('sys.stderr', new_callable=io.StringIO) as log:
            scan.return_value.stdout = ''
            production.check_visual_quality('unused.mp4', story)
            scan.assert_called_once()
            self.assertEqual(log.getvalue(), '')
            # No new subtitle during the third line, from 3.0 to 5.46 seconds.
            scan.return_value.stdout = (
                'frame:135 pts:135 pts_time:4.5\nlavfi.freezedetect.freeze_start=3.5\n'
                'frame:150 pts:150 pts_time:5\nlavfi.freezedetect.freeze_end=5\n'
            )
            production.check_visual_quality('unused.mp4', story)
            self.assertTrue(log.getvalue().strip())

    def test_black_threshold_uses_frame_count_even_at_eof(self):
        story = production.plan_next('party', [])
        with patch.object(production.subprocess, 'run') as scan, patch('sys.stderr', new_callable=io.StringIO) as log:
            scan.return_value.stdout = 'lavfi.black_start=7.93333\n'
            production.check_visual_quality('unused.mp4', story)
            self.assertIn('warning', log.getvalue())
            scan.return_value.stdout = 'lavfi.black_start=7.9\n'
            with self.assertRaisesRegex(RuntimeError, 'black'):
                production.check_visual_quality('unused.mp4', story)

    def test_visual_quality_blocks_black_and_missed_cues(self):
        story = production.plan_next('party', [])
        cases = {
            'black opening': 'frame:0 pts:0 pts_time:0\nlavfi.black_start=0\n'
                             'frame:30 pts:30 pts_time:1\nlavfi.black_end=1\n',
            'black ending': 'frame:210 pts:210 pts_time:7\nlavfi.black_start=7\n',
            'frozen reveal': 'frame:90 pts:90 pts_time:3\nlavfi.freezedetect.freeze_start=2\n'
                             'frame:120 pts:120 pts_time:4\nlavfi.freezedetect.freeze_end=4\n',
            'frozen ending': 'frame:150 pts:150 pts_time:5\nlavfi.freezedetect.freeze_start=4\n',
        }
        with patch.object(production.subprocess, 'run') as scan:
            for case, metadata in cases.items():
                with self.subTest(case=case), self.assertRaises(RuntimeError):
                    scan.return_value.stdout = metadata
                    production.check_visual_quality('unused.mp4', story)

    def test_visual_quality_blocks_missed_reaction_after_dialogue(self):
        story = production.extend_story(production.plan_next('party', []), 12)
        with patch.object(production.subprocess, 'run') as scan:
            scan.return_value.stdout = ('lavfi.freezedetect.freeze_start=9\n'
                                        'lavfi.freezedetect.freeze_end=11\n')
            with self.assertRaisesRegex(RuntimeError, 'reaction'):
                production.check_visual_quality('unused.mp4', story)

    def test_visual_scan_failure_is_not_a_clean_result(self):
        story = production.plan_next('party', [])
        for error in (subprocess.CalledProcessError(1, 'ffmpeg'), subprocess.TimeoutExpired('ffmpeg', 60)):
            with self.subTest(error=error), patch.object(production.subprocess, 'run', side_effect=error):
                with self.assertRaises(RuntimeError):
                    production.check_visual_quality('unused.mp4', story)

    def test_visual_failure_preserves_previous_output_and_skips_offline_planning(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'previous.mp4'
            output.write_bytes(b'previous')
            with (
                patch.object(production, 'encode', side_effect=lambda path, *a, **kw: path.write_bytes(b'new')),
                patch.object(production, 'verify_output') as verify,
                patch.object(production, 'check_visual_quality', side_effect=RuntimeError('black frames')) as scan,
            ):
                production.prepare('party', [])
                scan.assert_not_called()
                with self.assertRaisesRegex(RuntimeError, 'black frames'):
                    production.prepare('party', [], output, seconds=15)
                verify.assert_called_once()
                scan.assert_called_once()
                self.assertEqual(scan.call_args.args[0], verify.call_args.args[0])
                self.assertEqual(scan.call_args.args[1].duration, 15)
                self.assertEqual(output.read_bytes(), b'previous')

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
