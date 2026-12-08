"""Stable, local display IDs for Workbench cards."""
import re
from pathlib import Path

from usage_reporting import edit_lock, read, save


FILE = 'task-references.json'
CODE = re.compile(r'(?:CW|IW)[1-9][0-9]*')
SNAPSHOT_FIELDS = ('task_id', 'id', 'task_ids', 'title', 'label', 'deal_id',
                   'deal_key', 'key', 'why', 'short_action', 'link', 'url')


def assign(folder, plan):
    path = Path(folder) / FILE
    with edit_lock(folder, '.task-references.lock', wait=True):
        ledger = read(path, {'items': {}, 'last': {'CW': 0, 'IW': 0}})
        items = ledger['items']
        changed = False
        for lane, prefix in (('priorities', 'CW'), ('internal', 'IW')):
            for card in plan.get(lane, []):
                ident = card.get('task_id') or card.get('id')
                if not ident or ident in items:
                    continue
                ledger['last'][prefix] += 1
                items[ident] = {
                    'code': f"{prefix}{ledger['last'][prefix]}",
                    'snapshot': {key: card[key] for key in SNAPSHOT_FIELDS if key in card},
                }
                changed = True
        if changed:
            save(path, ledger)
        return items


def resolve(items, requested):
    code = requested.upper()
    if CODE.fullmatch(code):
        for ident, item in items.items():
            if item['code'] == code:
                return ident, item['snapshot']
    return requested, None
