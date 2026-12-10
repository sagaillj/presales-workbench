"""Read a dated recap tied to the completed daily review."""
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

TERMINAL = {'complete','completed','partial','completed_partial','completed_with_gaps','saved_partial'}
KINDS = {'calls','deal','feedback','calendar','prep','tasks','metrics','dfy'}


def read_object(path):
    try:
        if not path.is_file() or path.stat().st_size > 1_000_000:
            return {}
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data,dict) else {}


def clean_text(value, length):
    return value.strip()[:length] if isinstance(value,str) else ''


def source_links(entry):
    links = []
    raw = entry.get('links')
    for row in raw[:4] if isinstance(raw,list) else []:
        if not isinstance(row,dict):
            continue
        label = clean_text(row.get('label'),72)
        url = clean_text(row.get('url'),900)
        try:
            where = urlsplit(url)
            allowed = any(where.hostname == host or (where.hostname or '').endswith('.'+host)
                          for host in ('hubspot.com','slack.com','google.com','gong.io','hex.tech'))
        except ValueError:
            continue
        if label and where.scheme == 'https' and allowed and not (where.username or where.password):
            links.append({'label':label,'url':url})
    return links


def cards_for(review):
    recap = review.get('recap')
    cards = []
    for item in recap if isinstance(recap,list) else []:
        if (not isinstance(item,dict) or item.get('kind') not in KINDS
                or item.get('actor') != 'workbench' or item.get('verified') is not True
                or not clean_text(item.get('receipt'),300)):
            continue
        title = clean_text(item.get('title'),100)
        detail = clean_text(item.get('detail'),360)
        if title and detail:
            cards.append({'kind':item['kind'],'title':title,'detail':detail,'links':source_links(item)})
    return cards


def clock(value):
    if not isinstance(value,str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z','+00:00'))
        return parsed if parsed.utcoffset() is not None else None
    except ValueError:
        return None


def delegation_card(folder, day, zone, now):
    # Import lazily so the private and manager recap readers can use this
    # module without importing the portable DFY runner.
    import delegation_queue

    progress = read_object(folder / 'progress.json').get('tasks', {})
    titles = []
    for row in delegation_queue.entries(folder)['items'].values():
        finished = clock(row.get('finished_at'))
        if (row.get('status') == 'complete' and row.get('run') and finished
                and finished <= now and finished.astimezone(zone).date() == day
                and all(delegation_queue.has_outcome(progress.get(ident, {}))
                        for ident in delegation_queue.original_tasks(row))):
            titles.append(clean_text(row.get('title'),100) or 'Workbench task')
    count = len(titles)
    if not count:
        return None
    detail = ', '.join(titles[:3])
    if count > 3:
        detail += f', and {count - 3} more'
    return {'kind':'dfy','title':f'Completed {count} Do this for me {"task" if count == 1 else "tasks"}',
            'detail':detail,'links':[]}


def latest_execution(folder, zone_name):
    """Project the last saved daily run from the portable receipt store."""
    folder = Path(folder)
    processed = folder / 'review-executions' / 'processed'
    if processed.is_symlink() or processed.parent.is_symlink():
        return None
    try:
        zone = ZoneInfo(zone_name)
    except (ValueError, ZoneInfoNotFoundError):
        zone = timezone.utc
    now = datetime.now(timezone.utc)
    latest_run = None
    for path in processed.glob('*.json'):
        if path.is_symlink():
            continue
        receipt = read_object(path)
        review, run = receipt.get('review'), receipt.get('run')
        if (receipt.get('schema_version') != 1 or not isinstance(review,dict) or not isinstance(run,dict)
                or review.get('workflow') != 'daily' or not run.get('run_id')
                or review.get('run_id') != run['run_id'] or run.get('status') not in TERMINAL):
            continue
        if hashlib.sha256(json.dumps(receipt,sort_keys=True).encode()).hexdigest() != path.stem:
            continue
        started, finished = clock(run.get('started_at')), clock(run.get('finished_at'))
        if started and finished and started <= finished <= now and (
                latest_run is None or (started,finished,path.name) > latest_run[:3]):
            latest_run = (started,finished,path.name,review,run['status'])
    if latest_run is None:
        return None
    started, _, _, review, status = latest_run
    day = started.astimezone(zone).date()
    cards = with_delegation(cards_for(review),folder,day,zone,now)
    return ({'date':day.isoformat(),'cards':cards,'partial':status not in {'complete','completed'}}
            if cards else None)


def with_delegation(cards, folder, day, zone, now):
    if not any(card['kind'] == 'dfy' for card in cards[:5]):
        delegated = delegation_card(folder,day,zone,now)
        if delegated:
            return [*cards[:4],delegated]
    return cards[:5]


def latest(folder, *, owner=None, delegation_folder=None, zone=timezone.utc):
    paths = sorted(Path(folder).glob('????-??-??.json'), reverse=True)[:30]
    for path in paths:
        review = read_object(path)
        if (review.get('status') not in TERMINAL or not review.get('run_id')
                or not review.get('finished_at') or (owner and review.get('owner_email') != owner)):
            continue
        try:
            if date.fromisoformat(path.stem).isoformat() != path.stem:
                continue
        except ValueError:
            continue
        cards = cards_for(review)
        if delegation_folder is not None:
            cards = with_delegation(cards,delegation_folder,date.fromisoformat(path.stem),
                                    zone,datetime.now(timezone.utc))
        else:
            cards = cards[:5]
        return ({'date':path.stem,'cards':cards,
                 'partial':review['status'] not in {'complete','completed'}}
                if cards else None)
    return None
