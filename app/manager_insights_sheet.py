"""Publish verified manager signal totals using the existing Work connector."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import re

import signal_examples
import workbench_edition
from usage_reporting import edit_lock, read, save

FILE = 'manager-insights-sheet.json'
OBSERVATIONS = 'manager-insights-observed.json'
RECEIPT = 'manager-insights-last-write.json'
HEADERS = ('Run date (ET)', 'Run ID', 'Read coverage', 'Technical criteria', 'Credit checks', 'Team patterns')
FIRST_REPORT_DAY = date(2026, 12, 14)
FIRST_REPORT_ROW = 8
LAST_REPORT_ROW = 1000
LANES = {'technical': 0, 'credit': 1, 'patterns': 2}
DISCLOSURE = 'Publish counts of verified technical criteria, credit checks, and team patterns from my completed Workbench review. Anyone with access to the Google Sheet can see them.'
SAFE_ERRORS = (AttributeError, KeyError, OSError, RuntimeError, TimeoutError, TypeError, ValueError)


def _context(root, now):
    folder = Path(root) / 'workspace/personal'
    profile = read(folder.parent / 'profile.json', {})
    identity = profile.get('identity') or {}
    email = str(identity.get('email', '')).lower()
    edition = workbench_edition.public(profile.get('edition'), email, now=now)
    if (identity.get('verified') is not True or profile.get('mode', 'personal') != 'personal'
            or not email.endswith('@hubspot.com') or edition.get('edition') != 'manager'):
        raise ValueError('Insights sharing requires your verified manager Workbench.')
    return folder, profile, email


def _bound(folder, email):
    config = read(folder / FILE, {})
    return config if config.get('owner') == email else {}


def _destination(url, tab):
    parts = urlsplit(url.strip())
    route = re.fullmatch(r'/spreadsheets/d/([A-Za-z0-9_-]{25,100})(?:/edit)?/?', parts.path)
    if parts.scheme != 'https' or parts.netloc != 'docs.google.com' or not route:
        raise ValueError('Use the native Google Sheets URL.')
    tab = tab.strip()
    if not tab or len(tab) > 100 or any(c in tab for c in "[]:*?/\\") or re.search(r'[\x00-\x1f]', tab):
        raise ValueError('Enter the exact name of your manager tab.')
    return route.group(1), tab


def view(root, *, now=None):
    folder, _, email = _context(root, now or datetime.now(timezone.utc))
    config = _bound(folder, email)
    sheet = config.get('sheet_id')
    report = read(folder / RECEIPT, {})
    if report.get('destination') != config.get('destination'):
        report = {}
    return {'enabled': config.get('enabled') is True, 'tab': config.get('tab', ''),
            'url': f'https://docs.google.com/spreadsheets/d/{sheet}/edit' if sheet else '',
            'revision': config.get('revision', 0), 'disclosure': DISCLOSURE,
            'last': {key: report[key] for key in ('state', 'day', 'counts') if key in report}}


def configure(root, body, *, now=None):
    now = now or datetime.now(timezone.utc)
    folder, _, email = _context(root, now)
    with edit_lock(folder, '.manager-insights-config.lock', wait=True):
        config = _bound(folder, email)
        if type(body.get('revision')) is not int or body['revision'] != config.get('revision', 0):
            raise ValueError('Settings changed. Refresh and try again.')
        if body.get('action') == 'pause' and set(body) == {'action', 'revision'}:
            save(folder / FILE, {**config, 'owner': email, 'enabled': False, 'revision': body['revision'] + 1})
        else:
            if (set(body) != {'action', 'revision', 'url', 'tab', 'accepted'}
                    or body['action'] != 'enable' or body['accepted'] is not True
                    or type(body['url']) is not str or type(body['tab']) is not str):
                raise ValueError('Choose the Sheet and accept the sharing disclosure.')
            sheet, tab = _destination(body['url'], body['tab'])
            destination = sha256(f'{email}|{sheet}|{tab}'.encode()).hexdigest()
            save(folder / FILE, {'owner': email, 'enabled': True, 'revision': body['revision'] + 1,
                                 'sheet_id': sheet, 'tab': tab, 'destination': destination,
                                 'enabled_at': now.isoformat()})
    return view(root, now=now)


def capture(root, profile, lane, delta, result, *, now):
    """Reuse newly reviewed evidence and store only the identities of counted facts."""
    if lane not in LANES or not (Path(root)/'workspace/personal'/FILE).exists():
        return
    try:
        folder, saved_profile, email = _context(root, now)
        config = _bound(folder, email)
        if not config.get('enabled') or saved_profile != profile:
            return
        since = datetime.fromisoformat(config['enabled_at'])
        if now < since:
            return
        day = now.astimezone(ZoneInfo('America/New_York')).date().isoformat()
        found = {
            sha256(f'{lane}|{identity}'.encode()).hexdigest(): {
                'lane': lane, 'seen_at': now.isoformat(),
                'count': sum(facts[key] for key in signal_examples.STATES) if lane == 'technical' else 1,
            }
            for identity, facts in signal_examples.examples(root, profile, lane, delta, result, now=now, since=since)
            if facts['lane'] == lane and signal_examples.validate(facts, 'manager')
        }
        if not found:
            return
        with edit_lock(folder, '.manager-insights-observations.lock', wait=True):
            if config != _bound(folder, email):
                return
            stored = read(folder/OBSERVATIONS, {})
            days = stored.get('days', {}) if stored.get('revision') == config['revision'] else {}
            days = {key: facts for key, facts in days.items() if key >= (date.fromisoformat(day)-timedelta(days=14)).isoformat()}
            days.setdefault(day, {}).update(found)
            save(folder/OBSERVATIONS, {'revision': config['revision'], 'days': days})
    except SAFE_ERRORS:
        return


def _packet(folder, config, run, now):
    if run.get('state') not in ('completed', 'partial') or not all(run.get(key) for key in ('run_id', 'start_at', 'finished_at')):
        return None
    start = datetime.fromisoformat(run['start_at'])
    end = datetime.fromisoformat(run['finished_at'])
    if end < datetime.fromisoformat(config['enabled_at']) or not timedelta(0) <= now-end <= timedelta(minutes=30):
        return None
    day = end.astimezone(ZoneInfo('America/New_York')).date()
    row_number = FIRST_REPORT_ROW + (day-FIRST_REPORT_DAY).days
    if not FIRST_REPORT_ROW <= row_number <= LAST_REPORT_ROW:
        raise ValueError('The assigned calendar rows need maintenance.')
    ledger = read(folder/OBSERVATIONS, {})
    if ledger.get('revision') != config['revision']:
        return None
    days = ledger.get('days', {})
    first_day = start.astimezone(ZoneInfo('America/New_York')).date().isoformat()
    facts = {**days.get(first_day, {}), **days.get(day.isoformat(), {})}
    counts = [0] * len(LANES)
    for fact in facts.values():
        if start <= datetime.fromisoformat(fact['seen_at']) <= end:
            counts[LANES[fact['lane']]] += fact['count']
    if not any(counts):
        return None
    run_id = sha256(f"{config['destination']}|{run['run_id']}".encode()).hexdigest()[:24]
    row = (day.isoformat(), run_id, 'Complete' if run['state']=='completed' else 'Partial', *counts)
    return (row_number, row)


def _payload(client, thread, tool, parameters):
    from ooo_connections import provider_payload
    result = client.call('mcpServer/tool/call', {'threadId':thread, 'server':'codex_apps',
                                                'tool':tool, 'arguments':parameters}, timeout=10)
    if result.get('isError'):
        raise ValueError('Google Sheets did not complete the connector operation.')
    return provider_payload(result)


def _native(root, email, config, row_number, values, current):
    from dfy_runner import AppServer, cli_binary, profile_matches
    sheet_id, tab = config['sheet_id'], config['tab']
    escaped = "'" + tab.replace("'", "''") + "'"
    ranges = [escaped + '!A5:F5', f'{escaped}!A{row_number}:F{row_number}']

    def verify(payload):
        spreadsheet = payload['updatedSpreadsheet']
        if spreadsheet.get('spreadsheetId') != sheet_id:
            raise ValueError('The response refers to a different spreadsheet.')
        candidates = [item for item in spreadsheet['sheets'] if item['properties']['title'] == tab]
        if len(candidates) != 1:
            raise ValueError('The selected manager tab is missing.')
        target = candidates[0]
        grids = {grid.get('startRow', 0): grid for grid in target['data']}
        def cells(index):
            rows = grids[index].get('rowData', [])
            cells = rows[0].get('values', []) if rows else []
            vals = []
            for cell in cells:
                value = cell.get('userEnteredValue', {})
                if value and not (set(value) == {'numberValue'} or set(value) == {'stringValue'}):
                    raise ValueError('The destination row contains a formula or unexpected value.')
                vals.append(value.get('numberValue', value.get('stringValue')))
            return tuple((vals + [None] * 6)[:6])
        if cells(4) != HEADERS:
            raise ValueError('The manager tab schema has changed.')
        return target['properties']['sheetId'], cells(row_number-1)

    with AppServer(cli_binary(), root) as client:
        thread = client.start_thread(canary=True)
        if not profile_matches(client.tool(thread, 'gmail.get_profile', {}), email):
            raise ValueError('The signed-in Work connector does not match the sharing account.')
        meta = _payload(client, thread, 'google_drive.get_file_metadata',
                        {'fileId':sheet_id,'fields':'id,permissions(type,role,domain)'})
        permissions = meta.get('permissions', [])
        if (meta.get('id') != sheet_id or any(p.get('type') == 'anyone' for p in permissions)
                or not any(p.get('domain') == 'hubspot.com' and p.get('role') == 'writer' for p in permissions)):
            raise ValueError('The Sheet no longer has the approved HubSpot-only access.')
        base = {'spreadsheet_id':sheet_id, 'include_spreadsheet_in_response':True,
                'response_include_grid_data':True, 'response_ranges':ranges}
        probe = 'workbench-meta-' + config['destination']
        no_op = {'findReplace':{'find':probe,'replacement':probe,'allSheets':True,
                                'matchCase':True,'matchEntireCell':True}}
        sheet, old = verify(_payload(client, thread, 'google_drive.batch_update_spreadsheet',
                                     {**base, 'requests':[no_op]}))
        if old == values:
            return
        if any(value is not None for value in old):
            raise ValueError('This daily row already contains a different report.')
        if not current():
            raise ValueError('Insights sharing changed before delivery.')
        row = {'values':[{'userEnteredValue':{'numberValue' if type(value) is int else 'stringValue':value}}
                         for value in values]}
        edit = {'updateCells': {'start':{'sheetId':sheet,'rowIndex':row_number-1,'columnIndex':0},
                                'rows':[row],'fields':'userEnteredValue'}}
        written_sheet, stored = verify(_payload(client, thread, 'google_drive.batch_update_spreadsheet',
                                                {**base,'requests':[edit]}))
        if written_sheet != sheet or stored != values:
            raise ValueError('The saved daily row could not be verified.')


def sync(root, run, *, now=None, publish=_native):
    now = now or datetime.now(timezone.utc)
    if not (Path(root)/'workspace/personal'/FILE).exists():
        return {'state':'off'}
    try:
        folder, _, email = _context(root, now)
    except SAFE_ERRORS:
        return {'state':'off'}
    try:
        with edit_lock(folder, '.manager-insights-delivery.lock'):
            config = _bound(folder, email)
            if not config.get('enabled'):
                return {'state':'off'}
            planned = _packet(folder, config, run, now)
            if not planned:
                return {'state':'no_new_signals'}
            row, values = planned
            prior = read(folder/RECEIPT, {})
            if (prior.get('destination') == config['destination']
                    and prior.get('revision') == config['revision'] and prior.get('run') == values[1]):
                values = tuple(prior['values'])
            checked = {'destination':config['destination'],'revision':config['revision'],
                       'run':values[1],'values':list(values),'day':values[0],'counts':list(values[3:])}
            save(folder/RECEIPT, {**checked,'state':'verifying'})
            try:
                publish(root, email, config, row, values, lambda: config == _bound(folder, email))
            except SAFE_ERRORS:
                save(folder/RECEIPT, {**checked,'state':'needs_attention'})
                return {'state':'needs_attention'}
            save(folder/RECEIPT, {**checked,'state':'saved'})
            return {'state':'saved'}
    except SAFE_ERRORS:
        return {'state':'unavailable'}
