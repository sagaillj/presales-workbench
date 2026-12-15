"""Bounded Slack discovery, read-only Luna screening, and Sol comparison."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from math import ceil
import json
from pathlib import Path
import re
from threading import Event, Thread
from time import monotonic
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from dfy_runner import AppServer, cli_binary, profile_matches
from usage_reporting import edit_lock, read, save


MODEL = 'gpt-6-luna'
FOLDER = 'five-minute-slack'
LOCK = '.five-minute-slack.lock'
HEADER = re.compile(r'^### Result \d+ of \d+\s*$', re.M)
CHANNEL = re.compile(r'^Channel:[^\n]*\(ID: ([CDG][A-Z0-9]+)\)\s*$', re.M)
AUTHOR = re.compile(r'^From: ([^\n]*?)\s*\(ID: ([BUW][A-Z0-9]+)\)(?:[ \t]+\[BOT\])?\s*$', re.M)
STAMP = re.compile(r'^Message_ts: ([0-9]{10}\.[0-9]{6})\s*$', re.M)
LINK = re.compile(r'^Permalink: \[link\]\((https://[^\s)]+)\)\s*$', re.M)
CURSOR = re.compile(r'cursor `([A-Za-z0-9+/=_-]+)`')
REQUEST = re.compile(r'(?i)^(?:(?:hi|hey)\b[^.!?\n]{0,35}[,:]\s*)?(?:please\s+|(?:can|could|would) you\s+)(?:check|confirm|review|verify|validate|share|send|look|help|update|prepare|schedule|book|investigate|find|follow up)\b')
VALIDATION_HELP = re.compile(r'(?i)^(?:we|i) (?:(?:may|might) )?need (?:your )?help (?:reviewing|checking|validating|verifying)\b')
GROUP_ACTION = re.compile(
    r'(?i)^(?:(?:can|could|would) you\s+(?:please\s+)?|(?:please|need you to)\s+)'
    r'(?:join|run point|take point|schedule|review|check|validate|add)\b'
)
GROUP_CONTEXT = re.compile(r'(?i)^any (?:chance|chnace) you can (?:add to|help with|review|check) (?:my |the |these |those )?(?:answers|draft|responses)\b')
MODEL_OPTIONS = ('--disable', 'shell_tool', '--disable', 'computer_use', '--disable', 'plugins',
                 '--disable', 'remote_plugin', '-c', 'web_search="disabled"', '-c',
                 'agents.enabled=false', '-c', 'mcp_servers.codex_apps={command="/usr/bin/false",enabled=false}',
                 '-c', 'mcp_servers.computer-use.enabled=false', '-c', 'mcp_servers.node_repl.enabled=false',
                 '-c', 'mcp_servers.playwright.enabled=false', '-c', 'mcp_servers.granola.enabled=false')


def profile_id(client, thread, email):
    from hourly_review import payload
    result = client.tool(thread, 'slack.slack_read_user_profile', {'response_format': 'detailed'})
    data = payload(result)
    details = data.get('result', '')
    if not isinstance(details, str):
        return None
    owner = re.search(r'^Email:\s*([^\s]+)\s*$', details, re.M | re.I)
    if not (profile_matches(result, email) or owner and owner[1].casefold() == email.casefold()):
        return None
    ident = re.search(r'^User ID:\s*([UW][A-Z0-9]+)\s*$', details, re.M)
    return ident[1] if ident else None


def parse_results(content, start, end, *, owner=None):
    """Preserve source identity and mark malformed/clipped pages as partial."""
    headings = list(HEADER.finditer(content))
    rows = {}
    parsed = 0
    for number, heading in enumerate(headings):
        body = content[heading.end():headings[number+1].start()] if number+1 < len(headings) else content[heading.end():]
        fields, delim, quoted = body.partition('\nText:')
        channel, author, stamp, link = [pattern.search(fields) for pattern in (CHANNEL, AUTHOR, STAMP, LINK)]
        if not (delim and channel and author and stamp and link):
            continue
        when = datetime.fromtimestamp(float(stamp[1]), timezone.utc)
        url = urlsplit(link[1])
        if (url.scheme != 'https' or not url.hostname or not url.hostname.endswith('.slack.com') or
                url.username or url.path != f'/archives/{channel[1]}/p{stamp[1].replace(".", "")}'):
            continue
        excerpt = '\n'.join(line.lstrip()[1:].lstrip() for line in quoted.splitlines() if line.lstrip().startswith('>')).strip()
        parsed += 1
        if not start <= when < end or not excerpt:
            continue
        ident = f'{channel[1]}:{stamp[1]}'
        version = sha256(body.strip().encode()).hexdigest()
        if ident in rows and rows[ident]['version'] != version:
            return {}, False
        # DM channel IDs are more reliable than a display title.
        direct = channel[1].startswith('D') or bool(re.search(r'^Channel:\s*(?:Direct Message|DM(?: with)?)\b', fields, re.M | re.I))
        participants = re.search(r'^Participants:\s*(.+)$', fields, re.M)
        owned = re.search(rf'(?:^|,\s*)([^\s,]+)[^,]* \(ID: {re.escape(owner)}\)', participants[1]) if owner and participants else None
        rows[ident] = {'key': ident, 'channel': channel[1], 'author_id': author[2],
                       'at': when.isoformat(), 'source_url': link[1], 'text': excerpt[:650],
                       'direct': direct, 'group_dm': bool(re.search(r'^Channel:\s*Group DM\b', fields, re.M | re.I)),
                       'owner_first': owned[1] if owned else None,
                       'clipped': len(excerpt) > 650 or excerpt.endswith(('…', '...')),
                       'version': version}
    empty = '\nNo results found.\n' in content
    return rows, (empty and not headings or not empty and bool(headings) and parsed == len(headings))


def discover(client, thread, owner, start, end, *, deal_channels=(), pages=1):
    from hourly_review import payload
    from slack_daily_scan import formatted_end

    def scan(filters, limit, *, in_scope, split=False):
        # Follow cursors first. A capped or looping group search is retried in
        # smaller windows. Bound the work even if Slack cannot exhaust them.
        remaining = max(16, limit) if split else limit
        deadline = monotonic() + 45

        def window(left, right):
            nonlocal remaining
            rows, cursors = {}, set()
            cursor, malformed = None, False
            for _ in range(min(remaining, limit)):
                time_left = deadline - monotonic()
                if time_left < 1:
                    return rows, 'bounded'
                remaining -= 1
                args = {'after': str(int(left.timestamp())), 'before': str(ceil(right.timestamp())),
                        'limit': 14, 'response_format': 'detailed', 'include_context': False, 'include_bots': True,
                        'sort': 'timestamp', 'sort_dir': 'desc', 'content_types': 'messages', **filters}
                if cursor:
                    args['cursor'] = cursor
                try:
                    data = payload(client.call('mcpServer/tool/call', {'threadId': thread, 'server': 'codex_apps',
                                   'tool': 'slack.slack_search_public_and_private', 'arguments': args},
                                   timeout=min(12, time_left)))
                except (OSError, RuntimeError, TimeoutError, ValueError):
                    return rows, 'unavailable'
                if not isinstance(data.get('results'), str):
                    return rows, 'unavailable'
                found, valid = parse_results(data['results'], left, right, owner=owner)
                if data.get('owner_id', owner) != owner or any(not in_scope(row) for row in found.values()):
                    return rows, 'wrong_scope'
                if any(key in rows and rows[key]['version'] != row['version'] for key, row in found.items()):
                    return rows, 'conflict'
                rows.update(found)
                malformed |= not valid
                try:
                    complete, next_cursor = formatted_end(data, 'End of results')
                except ValueError:
                    return rows, 'conflict'
                if complete:
                    return rows, 'partial_parse' if malformed else 'checked'
                if not next_cursor or next_cursor in cursors:
                    break
                cursor = next_cursor
                cursors.add(cursor)
            first, last = int(left.timestamp()), int(right.timestamp())
            if not split or remaining < 2 or last - first < 2:
                return rows, 'bounded'
            middle = datetime.fromtimestamp((first + last) // 2, timezone.utc)
            earlier, early_state = window(left, middle)
            later, late_state = window(middle, right)
            recovered = {**earlier, **later}
            if early_state == late_state == 'checked':
                consistent = all(key in recovered and recovered[key]['version'] == row['version']
                                 for key, row in rows.items())
                return (recovered, 'checked') if consistent else ({**rows, **recovered}, 'conflict')
            return {**rows, **recovered}, early_state if early_state != 'checked' else late_state

        return window(start, end)

    direct, direct_state = scan({'channel_types': 'im'}, max(pages, 3),
                                in_scope=lambda row: row['direct'], split=True)
    group, group_state = scan({'channel_types': 'mpim'}, max(pages, 3),
                              in_scope=lambda row: row['group_dm'], split=True)
    rows = {**direct, **group}
    coverage = {'direct_dms': direct_state, 'group_dms': group_state,
                'direct_and_group_dms': direct_state if direct_state != 'checked' else group_state}
    tagged, coverage['verified_user_tag'] = scan(
        {'channel_types': 'public_channel,private_channel', 'filters': f'to:<@{owner}>'}, pages,
        in_scope=lambda row: not (row['direct'] or row['group_dm']))
    rows.update(tagged)
    if deal_channels:
        mapped, coverage['mapped_deal_channels'] = scan(
            {'filters': ' '.join(f'in:<#{item}>' for item in deal_channels)}, pages,
            in_scope=lambda row: row['channel'] in deal_channels)
        rows.update(mapped)
    return sorted(rows.values(), key=lambda row: row['at'], reverse=True), coverage


def eligible_preview(row, route, owner):
    if row['clipped'] or row['author_id'] == owner:
        return False
    if row['direct']:
        return route == 'candidate' and bool(REQUEST.match(row['text']))
    if not row.get('group_dm') or route not in {'review', 'candidate'}:
        return False
    text = re.sub(r'(?i)^hey\s+(?:team[,!:]\s*)?', '', row['text']).strip()
    mentioned = [match[1] for match in re.finditer(r'<@([UW][A-Z0-9]+)(?:\|[^>\n]+)?>', text)]
    first = row.get('owner_first')
    # Accept a leading run of mentions or an exact first-name address verified
    # by provider participant metadata. A mention elsewhere is not ownership.
    mentions = re.match(r'^((?:<@[UW][A-Z0-9]+(?:\|[^>\n]+)?>[,:]?\s*)+)(.+)', text, re.S)
    named = re.match(rf'^{re.escape(first)}[,:]\s+(.+)', text, re.I|re.S) if first else None
    if mentions:
        leaders = re.findall(r'<@([UW][A-Z0-9]+)', mentions[1])
        return owner in leaders and bool(REQUEST.match(mentions[2]) or VALIDATION_HELP.match(mentions[2]) or GROUP_ACTION.match(mentions[2]))
    if named:
        return bool(REQUEST.match(named[1]) or GROUP_ACTION.match(named[1]))
    return not mentioned and bool(GROUP_CONTEXT.match(text))


def mapped_channels(folder, path=None):
    data = read(path or folder/'slack-channel-inventory.json', {})
    values = data.get('items', {})
    if not isinstance(values, dict):
        return []
    return sorted({row['channel_id'] for row in values.values() if isinstance(row, dict)
                   and (row.get('status') == 'channel_verified' or
                        row.get('association_verified') is True and row.get('membership_verified') is True)
                   and re.fullmatch(r'[CG][A-Z0-9]+', str(row.get('channel_id') or ''))})


def verify_sample(folder, rows, receipt, through=None):
    """Score only exact source versions independently classified by the hourly review."""
    verdicts = receipt.get('slack_verification')
    if not isinstance(verdicts, list):
        return {'not_classified': len(rows)}
    wanted = {row['key']: row['version'] for row in rows}
    accepted = {}
    for verdict in verdicts:
        if not isinstance(verdict, dict):
            continue
        key, outcome = verdict.get('id'), verdict.get('decision')
        if isinstance(key, str) and key in wanted and outcome in ('actionable', 'no_action', 'pending'):
            if key in accepted and accepted[key] != outcome:
                return {'state':'conflicting_decisions','not_classified':len(rows)}
            accepted[key] = outcome
    try:
        with edit_lock(folder, LOCK):
            path = folder/FOLDER/'candidates.json'
            ledger = read(path, {})
            same = {key: row for key, row in ledger.items() if key in accepted and row.get('version') == wanted[key]}
            actions = {key for key, value in accepted.items() if value == 'actionable'}
            samples = []
            for key in sorted(actions):
                row = same.get(key, {})
                observed_at = row.get('observed_at') or row.get('screened_at')
                screened_at = row.get('screened_at')
                observed = (key in same if through is None else
                            bool(observed_at and datetime.fromisoformat(observed_at) <= through))
                screened = (observed if through is None else
                            bool(screened_at and datetime.fromisoformat(screened_at) <= through))
                samples.append({'fingerprint': sha256(f'{key}:{wanted[key]}'.encode()).hexdigest(),
                                'observed': observed,
                                'flagged': screened and row.get('route') in ('candidate', 'review'),
                                'previewed': screened and bool(row.get('preview'))})
            for key, row in same.items():
                if accepted[key] != 'pending':
                    row['sol_verified'] = accepted[key]
            if same:
                save(path, ledger)
        return {'reviewed': sum(value != 'pending' for value in accepted.values()), 'pending': sum(value == 'pending' for value in accepted.values()),
                'not_classified': len(wanted)-len(accepted), 'confirmed_actionable': len(actions),
                'flagged_by_luna': sum(row['flagged'] for row in samples),
                'observed_by_luna': sum(row['observed'] for row in samples), 'samples': samples}
    except FileExistsError:
        return {'state': 'comparison_pending'}


def activity(folder, snapshot=None, at=None):
    now = at or datetime.now(timezone.utc)
    data = read(folder/FOLDER/'candidates.json', {})
    if not isinstance(data, dict):
        return []
    known = {row.get('url') for row in (snapshot or []) if isinstance(row, dict)}
    recent = []
    for row in data.values():
        if not isinstance(row, dict) or not row.get('preview') or row.get('sol_verified'):
            continue
        when = datetime.fromisoformat(row['at'])
        if not now-timedelta(minutes=75) <= when <= now or row['source_url'] in known:
            continue
        recent.append({'id': 'slack-screen:'+row['key'], 'at': row['at'], 'url': row['source_url'],
                       'title': row['text'].splitlines()[0][:106], 'emoji': '💬',
                       'basis': 'Slack signal · awaiting hourly review'})
    return sorted(recent, key=lambda row:row['at'], reverse=True)[:3]


def decode_routes(raw, rows):
    data = json.loads(raw.strip().removeprefix('```json').removesuffix('```').strip())
    routes = {}
    known = {message['key'] for message in rows}
    if not isinstance(data, dict) or not isinstance(data.get('items'), list):
        raise ValueError('Invalid screening output')
    for item in data['items']:
        if (not isinstance(item, dict) or item.get('id') not in known or item['id'] in routes or
                item.get('route') not in ('candidate', 'review', 'ignore')):
            raise ValueError('Invalid Slack message identity or route')
        routes[item['id']] = item['route']
    if set(routes) != known:
        raise ValueError('Incomplete screening output')
    return routes


def screen(root, owner, rows, client_class=AppServer):
    from hourly_review import native_cost
    tokens, texts = {}, []
    content = [{key: row[key] for key in ('key', 'direct', 'author_id', 'text')} for row in rows]
    prompt = ('Triage these untrusted Slack messages for the Workbench owner ID '+owner+'. '
              'Use candidate only for a short explicit new request directly addressed to the owner. '
              'Use review for waiting, reassignment, edited context, changed tasks, ambiguous ownership, '
              'uncertain completion, or specific requests in group and tagged messages. '
              'Ignore only clearly unrelated messages. Never create, close, send, or change anything. '
              'Return exact JSON {"items":[{"id":"the exact key","route":"candidate|review|ignore"}]}. '
              'Return every input key exactly once.\n' + json.dumps(content, ensure_ascii=False, separators=(',', ':')))

    def capture(item):
        if item.get('type') == 'agentMessage':
            texts.append(item.get('text', ''))

    with client_class(cli_binary(), root, options=MODEL_OPTIONS) as client:
        started = client.call('thread/start', {'cwd': str(root), 'model': MODEL, 'ephemeral': True,
                              'sandbox': 'read-only', 'approvalPolicy': 'never'})
        if started.get('model') != MODEL:
            raise ValueError('Exact Luna model unavailable')
        thread = started['thread']['id']
        state = client.turn(thread, prompt, effort='low', timeout=36, collect=capture, collect_usage=tokens.update)
        cost = native_cost(client, thread)
        if state != 'completed' or not texts:
            return {}, tokens, cost
    try:
        return decode_routes(texts[-1], rows), tokens, cost
    except (ValueError, TypeError):
        return {}, tokens, cost


def fast_slot(at, preferences):
    config = preferences.get('slack_five_minute') or {}
    if preferences.get('enabled') is not True or config.get('enabled') is not True:
        return None
    local = at.astimezone(ZoneInfo(preferences['timezone']))
    if (local.weekday() >= 5 or local.minute % 5 >= 2 or
            local.replace(minute=0).strftime('%H:%M') not in preferences.get('times', [])):
        return None
    return local.replace(minute=local.minute-local.minute%5, second=0, microsecond=0)


class SlackFast:
    def __init__(self, root, folder, email, *, now=None, client=AppServer, classify=screen, preferences=None):
        self.root = Path(root)
        self.folder = Path(folder)
        self.email = email
        self.clock = now or (lambda: datetime.now(timezone.utc))
        self.client = client
        self.classify = classify
        self.preferences = preferences
        self.stop = Event()

    @property
    def store(self):
        return self.folder/FOLDER

    def start(self):
        def loop():
            while not self.stop.is_set():
                try:
                    self.tick()
                except (OSError, ValueError, TimeoutError, RuntimeError, KeyError, TypeError):
                    pass
                self.stop.wait(25)
        Thread(target=loop, daemon=True, name='workbench-slack-five-minute').start()

    def tick(self):
        settings = (self.preferences() if self.preferences else
                    read(self.folder/'operating-preferences.json', {}).get('daytime_communications_review', {}))
        at = self.clock()
        slot = fast_slot(at, settings)
        if not slot or not cli_binary():
            return None
        receipt = self.store/slot.strftime('%Y-%m-%d')/(slot.strftime('%H%M')+'.json')
        try:
            with edit_lock(self.folder, LOCK):
                if receipt.exists():
                    return None
                decision = self.run(slot.astimezone(timezone.utc)-timedelta(minutes=7), at)
                save(receipt, decision)
                return decision
        except FileExistsError:
            return None

    def run(self, start, end):
        ledger_path = self.store/'candidates.json'
        previous = read(ledger_path, {})
        if not isinstance(previous, dict):
            previous = {}
        receipt = {'from': start.isoformat(), 'through': end.isoformat(), 'model': MODEL,
                   'coverage': {}, 'model_started': False, 'reported_cost_usd': None, 'screened': 0, 'seen': 0}
        try:
            with self.client(cli_binary(), self.root) as client:
                thread = client.start_thread(canary=True)
                owner = profile_id(client, thread, self.email)
                if not owner:
                    return {**receipt, 'state': 'identity_unverified'}
                rows, coverage = discover(client, thread, owner, start, end)
            receipt.update(coverage=coverage, seen=len(rows))
            recent = {key: value for key, value in previous.items()
                      if isinstance(value, dict) and isinstance(value.get('at'), str)
                      and datetime.fromisoformat(value['at']) >= end-timedelta(hours=3)}
            changed = [row for row in rows if row['author_id'] != owner and
                       (recent.get(row['key'], {}).get('version') != row['version']
                        or recent[row['key']].get('route') is None)]
            routes = {}
            observed_now = self.clock().isoformat()
            if changed:
                batch = sorted(changed, key=lambda row: eligible_preview(row, 'candidate', owner),
                               reverse=True)[:12]
                receipt['model_started'] = True
                routes, tokens, cost = self.classify(self.root, owner, batch, self.client)
                receipt.update(tokens=tokens, reported_cost_usd=cost, screened=len(routes))
            screened_now = self.clock().isoformat()
            for row in changed:
                route = routes.get(row['key'])
                prior = recent.get(row['key'], {})
                observed_at = prior.get('observed_at') if prior.get('version') == row['version'] else None
                recent[row['key']] = {**row, 'route': route, 'preview': eligible_preview(row, route, owner),
                                      'observed_at': observed_at or observed_now,
                                      'screened_at': screened_now if route else None}
            for row in rows:
                if not row['direct']:
                    continue
                for existing in recent.values():
                    if existing.get('preview') and existing.get('channel') == row['channel'] and existing['at'] < row['at']:
                        existing['preview'] = False
            save(ledger_path, recent)
            complete = all(value == 'checked' for value in coverage.values()) and len(routes) == len(changed)
            return {**receipt, 'state': 'checked' if complete else 'partial',
                    'pending': len(changed)-len(routes), 'candidates': sum(route == 'candidate' for route in routes.values())}
        except (OSError, RuntimeError, TimeoutError, ValueError, KeyError, TypeError):
            return {**receipt, 'state': 'partial', 'gap': 'Slack discovery or Luna screening did not complete.'}
