"""Evaluate saved Slack UI unread evidence. No transport, mutations or storage.

UI interpretation and observation of uninterrupted human/agent interaction belong
to the reviewer. Hashes bind receipts to saved artifacts; they do not prove that
an unobservable cross-device human read did not occur. Unknown is never preserved.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

MAX_ARTIFACT_BYTES = 2_000_000
MAX_OPEN_TO_CHECK_SECONDS = 15
MAX_BEFORE_TO_OPEN_SECONDS = 60


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _clock(value):
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except (ValueError, TypeError, AttributeError):
        raise ValueError('Invalid UI observation clock') from None
    if result.tzinfo is None:
        raise ValueError('UI observation needs timezone')
    return result


def _exact(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError('Invalid unread evidence schema')


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', value):
        raise ValueError('Expected stable UI identity')
    return value


def _artifact(proof, excerpt_keys, required_ids=()):
    _exact(proof, {'path', 'sha256', *excerpt_keys})
    path = Path(proof['path'])
    if not path.is_absolute() or path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_ARTIFACT_BYTES:
        raise ValueError('Actual bounded UI artifact required')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != proof['sha256']:
        raise ValueError('UI artifact changed')
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        raise ValueError('Saved rendered text evidence required') from None
    for key in excerpt_keys:
        excerpt = proof[key]
        if not isinstance(excerpt, str) or not excerpt.strip() or excerpt not in text:
            raise ValueError('Missing actual UI evidence excerpt')
    if any(identity not in text for identity in required_ids):
        raise ValueError('UI identity or boundary absent from evidence')


def observation(record, now=None):
    _exact(record, {'workspace_id', 'user_id', 'conversation_id', 'thread_root_id',
                    'state', 'first_unread_id', 'observed_at', 'evidence'})
    ids = [_id(record[k]) for k in ('workspace_id', 'user_id', 'conversation_id')]
    if record['thread_root_id'] is not None:
        ids.append(_id(record['thread_root_id']))
    if record['state'] not in {'read', 'unread', 'unknown'}:
        raise ValueError('Unknown UI read state')
    if record['first_unread_id'] is not None:
        ids.append(_id(record['first_unread_id']))
    if record['state'] != 'unread' and record['first_unread_id'] is not None:
        raise ValueError('Boundary requires observed unread state')
    if _clock(record['observed_at']) > (now or datetime.now(timezone.utc)):
        raise ValueError('Future UI observation')
    keys = {'identity_excerpt', 'state_excerpt'}
    if record['first_unread_id'] is not None:
        keys.add('boundary_excerpt')
        if not isinstance(record['evidence'], dict) or record['first_unread_id'] not in record['evidence'].get('boundary_excerpt', ''):
            raise ValueError('Original unread boundary is not evidenced')
    _artifact(record['evidence'], keys, ids)
    return deepcopy(record)


def _same_scope(before, after):
    if any(before[k] != after[k] for k in ('workspace_id', 'user_id', 'conversation_id', 'thread_root_id')):
        raise ValueError('Unread evidence scope changed')
    if _clock(after['observed_at']) < _clock(before['observed_at']):
        raise ValueError('Unread evidence clock regressed')


def _result(status, reason, target=None):
    return {'status': status, 'reason': reason, 'preserved': status == 'preserved',
            'restoration_target_first_unread_id': target,
            'transport_performed': False, 'task_completion_inferred': False}


def preservation_status(before, after, now=None):
    """For reads without mutations. Any restoration must use verify_restoration."""
    before, after = observation(before, now), observation(after, now)
    _same_scope(before, after)
    if 'unknown' in {before['state'], after['state']}:
        return _result('unverified', 'unknown_prior_or_current_state')
    if before['state'] == 'read':
        return _result('preserved' if after['state'] == 'read' else 'not_preserved',
                       'originally_read' if after['state'] == 'read' else 'unread_created_in_read_conversation')
    if before['first_unread_id'] is None or (after['state'] == 'unread' and after['first_unread_id'] is None):
        return _result('unverified', 'original_or_current_boundary_unknown')
    if after['state'] == 'unread' and after['first_unread_id'] == before['first_unread_id']:
        return _result('preserved', 'exact_original_unread_boundary')
    return _result('not_preserved', 'original_unread_boundary_changed', before['first_unread_id'])


def restoration_preflight(before, consumed, opening, now=None):
    """A bounded scoped suggestion only; never executes Mark unread."""
    before, consumed = observation(before, now), observation(consumed, now)
    _same_scope(before, consumed)
    if before['state'] != 'unread' or before['first_unread_id'] is None:
        return _result('blocked', 'restore_requires_known_original_unread_boundary')
    if consumed['state'] != 'read':
        return _result('blocked', 'no_verified_agent_consumption')
    _exact(opening, {'action', 'before_digest', 'consumed_digest', 'observed_at',
                     'uninterrupted', 'human_activity', 'evidence'})
    expected = 'open_thread' if before['thread_root_id'] is not None else 'open_conversation'
    if opening['action'] != expected or opening['before_digest'] != digest(before) or opening['consumed_digest'] != digest(consumed):
        raise ValueError('Opening receipt does not match actual snapshots')
    _artifact(opening['evidence'], {'action_excerpt', 'continuity_excerpt'}, [before['conversation_id']])
    if opening['uninterrupted'] is not True or opening['human_activity'] != 'none_observed':
        return _result('blocked', 'human_change_or_unknown_interaction')
    start, opened, checked = map(_clock, [before['observed_at'], opening['observed_at'], consumed['observed_at']])
    if not start <= opened <= checked or (opened-start).total_seconds() > MAX_BEFORE_TO_OPEN_SECONDS or (checked-opened).total_seconds() > MAX_OPEN_TO_CHECK_SECONDS:
        return _result('blocked', 'stale_or_nonsequential_opening')
    return _result('restore_original_boundary', 'verified_uninterrupted_agent_consumption', before['first_unread_id'])


def verify_restoration(before, consumed, after, opening, restoration, now=None):
    """Require exact target, safe preflight and native unread readback after action."""
    check = restoration_preflight(before, consumed, opening, now)
    if check['status'] != 'restore_original_boundary':
        return check
    after = observation(after, now)
    _same_scope(consumed, after)
    _exact(restoration, {'action', 'target_first_unread_id', 'consumed_digest',
                         'after_digest', 'observed_at', 'uninterrupted',
                         'human_activity', 'evidence'})
    if restoration['action'] != 'mark_unread_from_original_boundary' or restoration['target_first_unread_id'] != before['first_unread_id']:
        return _result('blocked', 'restore_target_is_not_original_boundary')
    if restoration['consumed_digest'] != digest(consumed) or restoration['after_digest'] != digest(after):
        raise ValueError('Restoration receipt does not match actual snapshots')
    _artifact(restoration['evidence'], {'action_excerpt', 'continuity_excerpt'}, [before['conversation_id'], before['first_unread_id']])
    if before['first_unread_id'] not in restoration['evidence']['action_excerpt']:
        raise ValueError('Actual restoration action lacks the original boundary')
    if restoration['uninterrupted'] is not True or restoration['human_activity'] != 'none_observed':
        return _result('blocked', 'human_change_or_unknown_interaction')
    checked, restored, verified = map(_clock, [consumed['observed_at'], restoration['observed_at'], after['observed_at']])
    if not checked <= restored <= verified or (verified-checked).total_seconds() > MAX_OPEN_TO_CHECK_SECONDS:
        return _result('blocked', 'stale_or_nonsequential_restoration')
    return preservation_status(before, after, now)
