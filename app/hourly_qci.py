"""Owner-only QCI observations from existing reads. Never fetch a linked resource."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from urllib.parse import unquote, urlsplit

from usage_reporting import edit_lock, read, save


INSTRUCTION = """Private qci_evidence from already reviewed sources only: owner's specific positive_feedback, goal_progress (active goal_reference required), or contribution (owner's mentoring, enablement, AI or cross-team work even without praise). Each needs kind, source_url, at (ISO with offset), author, exact excerpt, relevance. For contribution include owner_email, project_id (stable slug), title, action (first person), beneficiary, attributed:true. See docs/QCI.md for optional fields. Skip invites, thanks, self-praise, private 1:1 details and others' work. No extra reads."""
FILE = 'hourly-qci-evidence.json'
# Drafts preserve exact deep links. Omit unsafe links instead of changing the source.
SENSITIVE = re.compile(
    r'(?:^|[?&#;/])[^?&#;/=]*(?:token|password|passwd|secret|signature|credential|api[_-]?key|'
    r'session[_-]?id|authorization|resourcekey)\s*=|(?:^|[?&#;/])(?:code|auth|sig|key|jwt|ticket)\s*=', re.I)


def text(value, limit=600):
    return value.strip() if isinstance(value, str) and len(value) <= limit else ''


def source(url):
    if not text(url, 1000) or re.search(r'[\s\\\x00-\x1f]', url):
        return None
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ''
        if (parsed.scheme != 'https' or not parsed.path.strip('/') or
                parsed.username is not None or parsed.port is not None or
                SENSITIVE.search(unquote(url))):
            return None
    except ValueError:
        return None
    if host.endswith('.slack.com'):
        return 'slack'
    if host.endswith('.gong.io'):
        return 'meeting_notes'
    return {'mail.google.com':'email', 'app.hubspot.com':'crm',
            'docs.google.com':'qci', 'drive.google.com':'qci'}.get(host)


def normalize(row, owner):
    """Whitelist observations, excluding raw transcripts and inferred ratings."""
    if (not isinstance(row, dict) or text(row.get('owner_email', owner)).casefold() != owner
            or row.get('attributed') is False or row.get('private_team_note') is True):
        return None
    item = {k:text(row.get(k)) for k in ('at', 'author', 'excerpt', 'relevance')}
    kind = row.get('kind')
    url = text(row.get('source_url'), 1000)
    if not all(item.values()) or not source(url) or kind not in ('positive_feedback','goal_progress','contribution','development'):
        return None
    try:
        observed = datetime.fromisoformat(item['at'].replace('Z','+00:00'))
        if observed.tzinfo is None:
            return None
        observed.astimezone(timezone.utc)
    except (ValueError,OverflowError):
        return None
    goal = text(row.get('goal_reference'),300)
    if kind == 'goal_progress' and not goal:
        return None
    item.update(kind=kind, source_url=url, goal_reference=goal or None)
    if kind == 'development':
        action = text(row.get('action'),400)
        if ('owner_email' not in row or row.get('attributed') is not True
                or not action.startswith('I ') or len(action)<8):
            return None
        item.update(action=action, owner_email=owner, attributed=True)
    if kind == 'contribution':
        project = text(row.get('project_id'),100)
        action = text(row.get('action'),400)
        title = text(row.get('title'),140)
        beneficiary = text(row.get('beneficiary'),160)
        if (row.get('attributed') is not True or 'owner_email' not in row or
                not re.fullmatch('[a-z0-9][a-z0-9._-]*',project) or not title or not beneficiary or
                not action.startswith('I ') or len(action)<8):
            return None
        item.update(project_id=project, title=title, action=action, beneficiary=beneficiary,
                    owner_email=owner, attributed=True)
        if row.get('scope') in ('expanded','core') and text(row.get('scope_basis'),300):
            item.update(scope=row['scope'], scope_basis=row['scope_basis'].strip())
        if row.get('outcome_verified') is True and text(row.get('outcome'),300):
            item.update(outcome=row['outcome'].strip(), outcome_verified=True)
        elif row.get('outcome_verified') is False:
            item.update(outcome_verified=False)
    return item


def identity(item):
    # A shared conversation can document several actions. Repeated reads of the
    # same source event must not count a changed summary as another contribution.
    fields = [item.get(k) for k in ('source_url','kind','at','excerpt','project_id')]
    try:
        fields[2] = datetime.fromisoformat(fields[2].replace('Z','+00:00')).astimezone(timezone.utc).isoformat()
    except (ValueError,AttributeError,OverflowError):
        pass
    return sha256(json.dumps(fields,ensure_ascii=False).encode()).hexdigest()


def stage(folder, receipt, owner, *, allowed=None, through=None):
    owner = text(owner).casefold()
    if not owner or not isinstance(receipt,dict) or not isinstance(receipt.get('qci_evidence'),list):
        return 0
    if text(receipt.get('owner_email',owner)).casefold()!=owner:
        return 0
    additions = {}
    for row in receipt['qci_evidence'][:64]:
        item = normalize(row,owner)
        if not item or (allowed is not None and source(item['source_url']) not in allowed):
            continue
        if through and datetime.fromisoformat(item['at'].replace('Z','+00:00')) > through:
            continue
        additions[identity(item)] = item
    if not additions:
        return 0
    path = folder/FILE
    if path.is_symlink():
        return 0
    try:
        with edit_lock(folder,'.hourly-qci-evidence.lock',wait=True):
            ledger = read(path, {'owner_email':owner,'items':{}})
            if (not isinstance(ledger,dict) or text(ledger.get('owner_email')).casefold()!=owner
                    or not isinstance(ledger.get('items'),dict)):
                return 0
            items=ledger['items']
            updates={}
            for key,row in additions.items():
                # Preserve pre-0.17.9 IDs and manual fields on matching events.
                old=sha256((row['source_url']+'|'+row['kind']).encode()).hexdigest()
                if isinstance(items.get(old),dict) and identity(items[old])==key:
                    key=old
                prior=items.get(key)
                if prior is not None and not isinstance(prior,dict):
                    continue
                merged={**(prior or {}),**row}
                if merged!=prior:
                    updates[key]=merged
            if updates:
                items.update(updates)
                save(path,ledger)
            return len(updates)
    except (OSError,ValueError,TypeError):
        return 0
