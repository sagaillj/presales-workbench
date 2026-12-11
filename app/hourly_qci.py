"""Stage attributed QCI evidence from items already read by an hourly check."""
from datetime import datetime
from hashlib import sha256
from urllib.parse import urlsplit

from usage_reporting import edit_lock, read, save


INSTRUCTION = """From sources you already read, add up to two qci_evidence items to the receipt when there is specific positive feedback attributed to the workspace owner or evidence of progress on an active goal. Each item needs kind (positive_feedback or goal_progress), source_url, at (ISO-8601 with timezone), author, exact excerpt, one-sentence relevance and goal_reference for goal_progress. Generic thanks, self-praise and ambiguous credit stay out. Consult the narrow current goals in docs/continuous-improvement.md only if the item warrants it. Keep this evidence private and separate from tasks. Do not run extra searches."""


def stage(folder, receipt, owner):
    if not isinstance(receipt.get('qci_evidence'), list):
        return 0
    additions = {}
    for row in receipt['qci_evidence'][:2]:
        if not isinstance(row, dict):
            continue
        kind = row.get('kind')
        keys = ('source_url', 'at', 'author', 'excerpt', 'relevance')
        if kind not in ('positive_feedback', 'goal_progress') or any(
                not isinstance(row.get(key), str) or not row[key].strip() for key in keys):
            continue
        try:
            url = urlsplit(row['source_url'])
            at = datetime.fromisoformat(row['at'].replace('Z', '+00:00'))
            host = url.hostname or ''
        except ValueError:
            continue
        if (not at.tzinfo or url.scheme != 'https' or not url.path.strip('/') or url.username or
                not (host == 'mail.google.com' or host.endswith('.slack.com') or
                     host == 'app.hubspot.com' or host.endswith('.gong.io'))):
            continue
        goal = row.get('goal_reference')
        if kind == 'goal_progress' and (not isinstance(goal, str) or not goal.strip()):
            continue
        normalized = {key: row[key].strip()[:600] for key in keys}
        normalized['source_url'] = row['source_url'].strip()[:1000]
        normalized.update(kind=kind, goal_reference=goal.strip()[:300] if isinstance(goal, str) else None)
        source_key = normalized['source_url'] + '|' + kind
        additions[sha256(source_key.encode()).hexdigest()] = normalized
    if not additions:
        return 0
    path = folder/'hourly-qci-evidence.json'
    try:
        with edit_lock(folder, '.hourly-qci-evidence.lock'):
            ledger = read(path, {'owner_email': owner, 'items': {}})
            if ledger.get('owner_email') != owner or not isinstance(ledger.get('items'), dict):
                return 0
            updates = {key: row for key, row in additions.items() if ledger['items'].get(key) != row}
            if updates:
                ledger['items'].update(updates)
                save(path, ledger)
            return len(updates)
    except (OSError, ValueError):
        return 0
