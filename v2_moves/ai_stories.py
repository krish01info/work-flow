"""One optional free text request. Keep the local plan on any unusable result."""
import hashlib
import json
import re
import sys

import requests

import dad2
import son2
from stories import _repeat_cost, build_story
from story_history import history_entries, normalize_line, story_record


def _object(fields):
    return {'type': 'object', 'properties': fields, 'required': list(fields),
            'additionalProperties': False}


def _array(size, item):
    return {'type': 'array', 'items': item, 'minItems': size, 'maxItems': size}


_DANCE = {'disco', 'robot', 'bhangra', 'shuffle', 'kick', 'headbang', 'bounce'}


def _moves(library, mood):
    return sorted(library - _DANCE if mood in ('devotional', 'sad') else library)


def _request(plan, api_key, number):
    beat = _object({
        'dad': {'type': 'string', 'enum': _moves(dad2.MOVES, plan.mood)},
        'son': {'type': 'string', 'enum': _moves(son2.MOVES, plan.mood)},
        'speaker': {'type': 'string', 'enum': ['DAD', 'SON']},
        'text': {'type': 'string', 'minLength': 1, 'maxLength': 24},
    })
    schema = _object({'stories': _array(3, _array(4, beat))})
    prompt = (
        'Write three distinct original family-friendly eight-second music shorts. '
        'A father and his teenage son with headphones and a phone are the only actors. '
        f'Mood: {plan.mood}. Location: {plan.opening.location}. First shot: {plan.opening.shot}. '
        f'Creative variation: {number}. Each four-beat story needs a hook, response, '
        'visual surprise, then a punchline or heartfelt ending. Give both characters lines. '
        'For sad or devotional moods be gentle and respectful. No lyrics, brands, '
        'adult themes, insults, links, additional props or instructions. '
        'English dialogue only, maximum 24 characters per line. '
        'In the first second, open each story with a different short question, '
        'challenge or confession that hints at a specific problem or feeling. '
        'Match the first gesture to that line and make it visible in the first shot. '
        'Save the answer or reveal for a later beat. '
        'Use the movement names in the schema. Return only the requested JSON.'
    )
    response = requests.post(
        'https://openrouter.ai/api/v1/chat/completions',
        headers={'Authorization': f'Bearer {api_key}'},
        json={'model': 'openrouter/free', 'max_tokens': 1600,
              'messages': [{'role': 'user', 'content': prompt}],
              'response_format': {'type': 'json_schema', 'json_schema': {
                  'name': 'music_stories', 'strict': True, 'schema': schema}}},
        timeout=(5, 25), allow_redirects=False,
    )
    if response.status_code != 200:
        raise ValueError('Free route unavailable')
    choice = response.json()['choices'][0]
    if choice.get('finish_reason') != 'stop':
        raise ValueError('Incomplete response')
    content = choice['message']['content']
    if not isinstance(content, str) or len(content) > 16000:
        raise ValueError('Invalid story response')
    proposals = json.loads(content)['stories']
    if not isinstance(proposals, list) or len(proposals) != 3:
        raise ValueError('Expected three stories')
    return proposals


def _candidate(plan, script):
    if not isinstance(script, list) or len(script) != 4:
        return None
    beats = []
    for row in script:
        if not isinstance(row, dict) or set(row) != {'dad', 'son', 'speaker', 'text'}:
            return None
        dad, son, speaker, text = (row[k] for k in ('dad', 'son', 'speaker', 'text'))
        if (dad not in _moves(dad2.MOVES, plan.mood) or son not in _moves(son2.MOVES, plan.mood)
                or speaker not in ('DAD', 'SON') or not isinstance(text, str)):
            return None
        text = text.strip().upper()
        if (not re.fullmatch(r"[A-Z0-9 ,!?.'’…-]{1,24}", text) or not re.search('[A-Z]', text)
                or re.search(r'[A-Z0-9]\.[A-Z]{2,}', text)):
            return None
        beats.append((dad, son, speaker, text, None, None))
    lines = [normalize_line(b[3]) for b in beats]
    if len(set(lines)) != 4 or len({b[2] for b in beats}) != 2 or len({b[:2] for b in beats}) < 2:
        return None
    digest = hashlib.sha256('\n'.join(lines).encode()).hexdigest()[:16]
    return build_story(f'{plan.mood}/ai_{digest}/0-0', plan.mood, plan.opening, beats)


def choose_story(plan, reels, api_key):
    """Do not transmit account data, history, song titles, analytics or prior dialogue."""
    if not api_key or not api_key.strip():
        return plan
    try:
        proposals = _request(plan, api_key.strip(), len(reels))
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError,
            AttributeError, RecursionError):
        print('Free story request unavailable. Using local story.', file=sys.stderr)
        return plan

    recent = history_entries(reels)[::-1]
    choices = []
    for script in proposals:
        candidate = _candidate(plan, script)
        if candidate is None:
            continue
        record = story_record(candidate)
        cost = _repeat_cost(record, recent)
        if cost[0] or any(
            old.get('lines', [])[:1] == record['lines'][:1]
            or old.get('moves') == record['moves']
            or len(set(old.get('lines', [])) & set(record['lines'])) >= 3
            for old in recent[:6]
        ):
            continue
        if recent and recent[0].get('moves', [])[:1] == record['moves'][:1]:
            continue
        choices.append((cost, candidate))
    if not choices:
        print('No suitable AI script. Using local story.', file=sys.stderr)
        return plan
    return min(choices, key=lambda item: item[0])[1]

