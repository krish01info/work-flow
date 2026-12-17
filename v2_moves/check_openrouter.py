"""Text-only tests. No key, network, encoder or media needed."""
import json
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

import requests

import ai_stories as ai
import production
from stories import plan_next
from story_history import history_entries, story_record


def script(hook='WHO HIT REPLAY?'):
    return [
        dict(dad='think', son='nod', speaker='DAD', text=hook),
        dict(dad='listen', son='hide', speaker='SON', text='THE PHONE DID.'),
        dict(dad='tap', son='glance', speaker='SON', text='WHY ARE YOU DANCING?'),
        dict(dad='wink', son='laugh', speaker='DAD', text='MY SHOES DID IT.'),
    ]


def response(*scripts):
    content = json.dumps({'stories': scripts})
    result = Mock(status_code=200)
    result.json.return_value = {'choices': [
        {'finish_reason': 'stop', 'message': {'content': content}}]}
    return result


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.post = self.enterContext(patch.object(ai.requests, 'post'))
        self.enterContext(patch.object(production, 'encode', side_effect=AssertionError('media')))
        self.reels = [{'title': 'PRIVATE TITLE', 'reel_id': 'PRIVATE ID'}]
        self.local = plan_next('party', self.reels)

    def choose(self):
        return ai.choose_story(self.local, self.reels, 'dummy')

    def test_off_by_default(self):
        self.assertEqual(production.prepare('party', self.reels)['v2_story'], story_record(self.local))
        self.assertIs(ai.choose_story(self.local, self.reels, ' '), self.local)
        self.post.assert_not_called()

    def test_free_only_private_prompt_and_worker_output(self):
        self.post.return_value = response([], script(), None)
        out = production.prepare('party', self.reels, api_key='dummy')
        self.assertEqual(out['caption_hook'], 'WHO HIT REPLAY?')
        self.assertEqual(out['final_duration'], 8)
        self.assertTrue(out['v2_story']['story_id'].startswith('party/ai_'))
        self.assertEqual(history_entries([out]), [out['v2_story']])
        self.post.assert_called_once()
        kwargs = self.post.call_args.kwargs
        self.assertFalse(kwargs['allow_redirects'])
        self.assertEqual(kwargs['json']['model'], 'openrouter/free')
        self.assertNotIn('PRIVATE', json.dumps(kwargs['json']))
        self.assertNotIn('dummy', json.dumps(kwargs['json']))
        self.assertNotIn('models', kwargs['json'])

    def test_invalid_duration_rejected_before_request(self):
        for seconds in (None, True, 7, 8.5, '15', 31):
            with self.subTest(seconds=seconds), self.assertRaises(ValueError):
                production.prepare('party', self.reels, api_key='dummy', seconds=seconds)
        self.post.assert_not_called()

    def test_extended_story_output(self):
        self.post.return_value = response([], script(), None)
        video = dict(codec_type='video', codec_name='h264', pix_fmt='yuv420p', width=1080,
                     height=1920, nb_read_frames='450', avg_frame_rate='30/1', duration='15')
        audio = dict(codec_type='audio', codec_name='aac', duration='15')
        output = Path('unused.mp4')
        with (patch.object(production, 'encode') as encode,
              patch.object(production.subprocess, 'run') as probe,
              patch.object(Path, 'replace') as replace,
              patch.object(production, 'playback_scene_at', wraps=production.playback_scene_at) as cue):
            probe.return_value.stdout = json.dumps({'streams': [video, audio]})
            out = production.prepare('party', self.reels, output, api_key='dummy', seconds=15)
            self.assertEqual(out['caption_hook'], 'WHO HIT REPLAY?')
            self.assertEqual(out['final_duration'], 15)
            self.assertEqual(cue.call_count, 450)
            self.assertEqual(cue.call_args.args[0], 449)
            self.assertEqual(encode.call_args.args[1].duration, 15)
            self.assertTrue(encode.call_args.kwargs['silent'])
            replace.assert_called_once_with(output)
            for streams in ([dict(video, nb_read_frames='449'), audio],
                            [dict(video, duration='8'), audio], [video, dict(audio, duration='8')]):
                probe.return_value.stdout = json.dumps({'streams': streams})
                with self.assertRaises(RuntimeError):
                    production.verify_output(output, seconds=15)

    def test_thirty_second_story_output(self):
        self.post.return_value = response([], script(), None)
        video = dict(codec_type='video', codec_name='h264', pix_fmt='yuv420p', width=1080,
                     height=1920, nb_read_frames='900', avg_frame_rate='30/1', duration='30')
        audio = dict(codec_type='audio', codec_name='aac', duration='30')
        output = Path('unused.mp4')
        with (patch.object(production, 'encode') as encode,
              patch.object(production.subprocess, 'run') as probe,
              patch.object(Path, 'replace'),
              patch.object(production, 'playback_scene_at', wraps=production.playback_scene_at) as cue):
            probe.return_value.stdout = json.dumps({'streams': [video, audio]})
            out = production.prepare('party', self.reels, output, api_key='dummy', seconds=30)
            self.assertEqual(out['final_duration'], 30)
            self.assertEqual(cue.call_count, 900)
            self.assertEqual(cue.call_args.args[0], 899)
            self.assertEqual(encode.call_args.args[1].duration, 30)
            probe.return_value.stdout = json.dumps({'streams': [dict(video, nb_read_frames='899'), audio]})
            with self.assertRaises(RuntimeError):
                production.verify_output(output, seconds=30)

    def test_failures_do_not_retry_or_log_secrets(self):
        for failure in (requests.Timeout('dummy'), requests.ConnectionError('dummy'),
                        Mock(status_code=429), Mock(status_code=401), Mock(status_code=500),
                        response([]), Mock(status_code=200, json=Mock(return_value={})),
                        Mock(status_code=200, json=Mock(side_effect=ValueError('dummy')))):
            self.post.reset_mock()
            self.post.side_effect = [failure]
            with patch('sys.stderr') as stderr:
                self.assertIs(self.choose(), self.local)
                self.assertNotIn('dummy', str(stderr.mock_calls))
            self.post.assert_called_once()

    def test_bad_suggestions_fall_back(self):
        for field, value in [('dad', 'fly'), ('son', []), ('speaker', 'OTHER'), ('text', ''),
                             ('text', 'x'*25), ('text', 'https://spam'), ('text', 'a\nb')]:
            bad = script()
            bad[0][field] = value
            self.post.return_value = response(None, bad, ['missing'])
            self.assertIs(self.choose(), self.local)

    def test_recent_dialogue_and_actions_lose_to_fresh_story(self):
        self.post.return_value = response(script(), [], [])
        previous = self.choose()
        self.reels.append({'v2_story': story_record(previous)})
        fresh = deepcopy(script('ONE DANCE?'))
        fresh[0]['dad'] = 'wave'
        fresh[1]['text'] = 'ONLY ONE.'
        fresh[2]['text'] = 'IS THIS A MEDLEY?'
        self.post.return_value = response(script(), script('WHO HIT REPLAY!'), fresh)
        self.assertEqual(self.choose().episode.lines[0][3], 'ONE DANCE?')
        self.post.return_value = response(script(), script('WHO HIT REPLAY!'), [])
        self.assertIs(self.choose(), self.local)

    def test_quiet_mood_and_truncated_response(self):
        dance = script()
        dance[0]['dad'] = 'disco'
        self.assertIsNone(ai._candidate(plan_next('devotional', []), dance))
        self.post.return_value = response(script(), [], [])
        self.post.return_value.json.return_value['choices'][0]['finish_reason'] = 'length'
        self.assertIs(self.choose(), self.local)


if __name__ == '__main__':
    unittest.main()
