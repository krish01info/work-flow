"""V2 worker for the Reel builder. The default is a data-only preflight."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from fractions import Fraction

from demo import FPS, SECONDS, encode, playback_scene_at, read_reels
from stories import MAX_DURATION, extend_story, plan_next
from story_history import story_record
from ai_stories import choose_story


SUPPORTED_SECONDS = range(SECONDS, MAX_DURATION + 1)


def verify_output(path, seconds=SECONDS):
    result = subprocess.run(
        ['ffprobe', '-v', 'error', '-count_frames', '-show_streams', '-of', 'json', str(path)],
        check=True, capture_output=True, text=True, timeout=60,
    )
    streams = json.loads(result.stdout)['streams']
    video = next((s for s in streams if s.get('codec_type') == 'video'), {})
    audio = next((s for s in streams if s.get('codec_type') == 'audio'), {})
    if not (video.get('codec_name') == 'h264' and video.get('pix_fmt') == 'yuv420p'
            and (video.get('width'), video.get('height')) == (1080, 1920)
            and video.get('nb_read_frames') == str(FPS * seconds)
            and Fraction(video.get('avg_frame_rate', '0')) == FPS
            and audio.get('codec_name') == 'aac'
            and all(abs(float(s.get('duration', 0)) - seconds) < .05 for s in (video, audio))):
        raise RuntimeError('V2 output failed stream, frame count or duration checks')


def _visual_intervals(metadata, seconds):
    """Use event times, not the later frame where FFmpeg reports a freeze."""
    active = {}
    for line in metadata.splitlines():
        key, _, value = line.partition('=')
        prefix, _, event = key.rpartition('_')
        kind = {'lavfi.black': 'black', 'lavfi.freezedetect.freeze': 'freeze'}.get(prefix)
        if not kind or event not in ('start', 'end'):
            continue
        try:
            when = float(value)
        except ValueError as exc:
            raise RuntimeError(f'Invalid V2 scan event: {line}') from exc
        if not 0 <= when <= seconds:
            raise RuntimeError(f'Invalid V2 scan event: {line}')
        if event == 'start':
            if kind in active:
                raise RuntimeError(f'Duplicate V2 scan event: {line}')
            active[kind] = when
        else:
            start = active.pop(kind, None)
            if start is None or when <= start:
                raise RuntimeError(f'Invalid V2 scan interval: {line}')
            yield kind, start, when
    # No end marker is emitted when the problem persists through the last frame.
    for kind, start in active.items():
        yield kind, start, seconds


def _missed_change(story, start, end):
    episode = story.episode
    # Compare settled captions, allowing for the gap and entrance animation.
    for previous, current in zip(episode.lines, episode.lines[1:]):
        if (previous[2:] != current[2:] and start <= previous[1] - .1
                and end >= current[0] + .2):
            return 'subtitle change'
    tracks = (episode.father, episode.son)
    for track in tracks:
        for (_, before), (cue, after) in zip(track.cues, track.cues[1:]):
            if (cue >= SECONDS and before != after
                    and start <= cue - .2 and end >= cue + .2):
                return 'reaction change'
    if (start <= story.duration - .5 and end == story.duration
            and any(track.cues[-1][1] != track.cues[0][1] for track in tracks)):
        return 'return to opening pose'
    return None


def check_visual_quality(path, story):
    """Scan the decoded candidate once. Reserve stdout for the worker's JSON."""
    filters = ('blackdetect=d=0:pic_th=0.99:pix_th=0.05,'
               'freezedetect=n=-60dB:d=0.5,metadata=mode=print:file=-')
    try:
        result = subprocess.run(
            ['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', str(path),
             '-map', '0:v:0', '-vf', filters, '-f', 'null', '-'],
            check=True, capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f'V2 visual scan failed: {getattr(exc, "stderr", None) or exc}') from exc
    for kind, start, end in _visual_intervals(result.stdout, story.duration):
        interval = f'{kind} at {start:.3f}s-{end:.3f}s'
        if kind == 'black':
            # FFmpeg rounds timestamps, so compare whole frames.
            if round((end - start) * FPS) >= 3:
                raise RuntimeError(f'V2 black frames detected: {interval}')
        else:
            change = _missed_change(story, start, end)
            if change:
                raise RuntimeError(f'V2 unexpected {interval} across {change}')
        print(f'V2 warning: {interval} (allowed)', file=sys.stderr)


def prepare(mood, reels, output=None, *, api_key=None, seconds=SECONDS):
    if type(seconds) is not int or seconds not in SUPPORTED_SECONDS:
        raise ValueError(f'Expected a whole number of seconds from {SECONDS} to {MAX_DURATION}')
    story = plan_next(mood, reels)
    if api_key:
        story = choose_story(story, reels, api_key)
    story = extend_story(story, seconds)
    # Resolve every control cue before starting the expensive part.
    for index in range(FPS * story.duration):
        playback_scene_at(index, story=story)
    if output is not None:
        with tempfile.TemporaryDirectory(dir=output.parent) as folder:
            candidate = Path(folder) / 'story.mp4'
            encode(candidate, story, len(reels), silent=True)
            verify_output(candidate, story.duration)
            check_visual_quality(candidate, story)
            candidate.replace(output)
    return {
        'v2_story': story_record(story),
        'caption_hook': story.episode.lines[0][3],
        'final_duration': story.duration,
        'clip': {'name': 'v2/' + story.opening.location, 'mood': story.mood,
                 'thumb_offset_ms': 3500},
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mood', required=True)
    parser.add_argument('--history', required=True, type=Path)
    parser.add_argument('--seconds', type=int, choices=SUPPORTED_SECONDS, default=SECONDS)
    parser.add_argument('--render-to', type=Path)
    args = parser.parse_args()
    # Ordinary preflight and compatibility checks must remain offline.
    key = os.environ.pop('OPENROUTER_API_KEY', None)
    if args.render_to is None or os.getenv('V2_USE_OPENROUTER', 'true').strip().lower() != 'true':
        key = None
    print(json.dumps(prepare(args.mood, read_reels(args.history), args.render_to,
                             api_key=key, seconds=args.seconds)))

