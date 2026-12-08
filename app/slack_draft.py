"""Resolve an active draft to its saved Slack conversation before native handoff."""
import json
import re
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit


HELPER = Path('runtime/Workbench Slack Draft.app/Contents/MacOS/WorkbenchSlackDraft')
NATIVE_LOCK = threading.Lock()


def destination(state, communication_id):
    rows = state.get('communications', {}).get('items', [])
    draft = next((row for row in rows if row.get('id') == communication_id), None)
    if draft is not None:
        if (draft.get('ready') is False or draft.get('copy_ready') is False
                or draft.get('scope_changed') or draft.get('source_changed')
                or draft.get('status') in {'verified_sent', 'sent_verified'}):
            return None
        task_id = draft.get('task_id')
        recipient = draft.get('recipient_name')
        delivery = draft.get('delivery') or {}
    else:
        task_id = communication_id
        row = next((item for item in state.get('morning_plan', {}).get('priorities', [])
                    if item.get('task_id') == task_id and item.get('external_view') == 'first-touchpoints'), {})
        intake = row.get('intake') or {}
        if (intake.get('copy_ready') is not True
                or intake.get('status') in {'outreach_sent', 'existing_contact_verified',
                                           'assignment_and_existing_contact_verified_remaining_prep_open'}):
            return None
        recipient = row.get('recipient_name') or intake.get('rep') or intake.get('ae')
        delivery = intake.get('delivery') or {}

    progress = state.get('progress', {}).get('tasks', {}).get(task_id, {})
    if progress.get('done') or progress.get('archived'):
        return None
    if (not isinstance(recipient, str) or not recipient.strip() or delivery.get('verified') is not True
            or delivery.get('recipient_name') != recipient):
        return None
    team = delivery.get('slack_team_id', '')
    conversation = delivery.get('slack_channel_id', '')
    if not re.fullmatch(r'[TE][A-Z0-9]{6,}', str(team)) or not re.fullmatch(r'[CDG][A-Z0-9]{6,}', str(conversation)):
        return None
    try:
        url = urlsplit(delivery.get('web_url', ''))
    except ValueError:
        return None
    if (url.scheme, url.netloc, url.path.rstrip('/')) != ('https', 'app.slack.com', f'/client/{team}/{conversation}'):
        return None
    return {'team': team, 'conversation': conversation, 'composer': delivery.get('channel_name') or recipient}


def prepare(directory, state, body):
    ident, text = body.get('communication_id'), body.get('text')
    if not isinstance(ident, str) or not ident or not isinstance(text, str) or not 0 < len(text.strip()) <= 6500:
        raise ValueError('An active Slack draft and message text are required.')
    target = destination(state, ident)
    if not target:
        return {'state': 'destination_unavailable'}
    helper = directory / HELPER
    if sys.platform != 'darwin' or not helper.is_file():
        return {'state': 'manual'}
    if not NATIVE_LOCK.acquire(blocking=False):
        return {'state': 'busy'}
    try:
        result = subprocess.run([str(helper)], input=json.dumps({**target, 'text': text}),
                                capture_output=True, text=True, timeout=12, check=False)
    except subprocess.TimeoutExpired:
        return {'state': 'unverified'}
    except OSError:
        return {'state': 'manual'}
    finally:
        NATIVE_LOCK.release()
    status = result.stdout.strip()
    if status not in {'inserted', 'existing_draft', 'manual', 'manual_opened', 'permission_required', 'unverified'}:
        status = 'unverified'
    return {'state': status}
