"""Intent and readback for the exact Slack DM approved with a delegated draft."""
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from slack_draft import destination
from usage_reporting import edit_lock, read, save

FILE = 'delegation-slack.json'


def approval_for(state, task, body):
    text = body.get('slack_text')
    if not isinstance(text, str) or not 0 < len(text.strip()) <= 6500:
        raise ValueError('Provide the displayed Slack draft.')
    if task.get('external_view') != 'first-touchpoints':
        raise ValueError('Only New deal Slack drafts use this action.')
    ident = task.get('task_id') or task.get('id')
    rows = state.get('communications', {}).get('items', [])
    draft = next((row for row in rows if row.get('task_id') == ident), {})
    channel = draft.get('channel') or (task.get('intake') or {}).get('channel') or 'Slack'
    if not str(channel).casefold().startswith('slack'):
        raise ValueError('The active draft uses a different channel.')
    target = destination(state, draft.get('id') or ident)
    if not target or not target['conversation'].startswith('D'):
        raise ValueError('Verify the assigned rep’s exact Slack DM and open the current draft first.')
    sender = state.get('profile', {}).get('identity', {}).get('email')
    if not isinstance(sender, str) or '@' not in sender:
        raise ValueError('Verify your work identity before sending.')
    return {'type': 'slack_outreach', 'target': target, 'sender': sender, 'message': text,
            'task_ids': task.get('task_ids') or [ident]}


def verified(folder, ident, approval):
    receipt = read(Path(folder) / FILE, {}).get(ident, {})
    return receipt.get('status') == 'verified' and receipt.get('approval') == approval


def record(folder, ident, run, action, evidence):
    row = read(Path(folder) / 'do-for-me-batch.json', {}).get('items', {}).get(ident, {})
    approval = row.get('approval') or {}
    if row.get('status') != 'running' or row.get('run') != run or approval.get('type') != 'slack_outreach':
        raise ValueError('Claim the exact Slack draft first.')
    path = Path(folder) / FILE
    with edit_lock(folder, '.delegation-slack.lock'):
        receipts = read(path, {})
        previous = receipts.get(ident)
        if action == 'slack-intent':
            if previous:
                return {'can_submit': False, 'previous': previous}
            if any(evidence.get(field) != approval['target'][field] for field in ('team', 'conversation')):
                raise ValueError('Reverify the exact Slack workspace and recipient DM before sending.')
            if any(other.get('status') == 'intent' and all(other.get('approval', {}).get('target', {}).get(field) == approval['target'][field]
                       for field in ('team', 'conversation'))
                   for other in receipts.values()):
                return {'can_submit': False, 'reason': 'A prior send in this DM needs native readback.'}
            receipts[ident] = {'status': 'intent', 'approval': approval, 'at': datetime.now().astimezone().isoformat()}
            save(path, receipts)
            return {'can_submit': True}
        if action != 'slack-verify' or not previous or previous['approval'] != approval:
            raise ValueError('Reconcile the existing Slack intent.')
        url = urlsplit(evidence.get('url', ''))
        channel = approval['target']['conversation']
        sent = datetime.fromisoformat(evidence['sent_at'])
        if sent.tzinfo is None:
            raise ValueError('Use the native timezone-aware message time.')
        if (url.scheme != 'https' or not (url.hostname or '').endswith('.slack.com')
                or not re.fullmatch(r'/archives/' + re.escape(channel) + r'/p\d{16,}', url.path)
                or evidence.get('message') != approval['message'] or evidence.get('sender') != approval['sender']
                or sent < datetime.fromisoformat(previous['at'])):
            raise ValueError('The Slack readback does not match this approved send.')
        previous.update(status='verified', url=evidence['url'])
        save(path, receipts)
        return {'status': 'verified'}
