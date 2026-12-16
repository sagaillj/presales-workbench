"""Read-only deterministic intake for the individual-contributor Slack review."""
from argparse import ArgumentParser
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from time import monotonic
from urllib.parse import parse_qs, urlsplit
import json
import re

from dfy_runner import AppServer, cli_binary
from hourly_review import payload, slack_identity
from slack_fast import CHANNEL, CURSOR, HEADER, LINK, STAMP
from usage_reporting import read, save

CHANNEL_ID = re.compile(r'[CDG][A-Z0-9]+')
MESSAGE_TS = re.compile(r'\d{10}\.\d{6}')
HISTORY_HEADER = re.compile(r'^=== Message from .*?\(([UW][A-Z0-9]+)\).*? ===[ \t]*$', re.M)
HISTORY_TS = re.compile(r'^Message TS:\s*(\d{10}\.\d{6})$', re.M)
REPLIES = re.compile(r'^(?:Reply count|Replies):\s*([0-9]+)\b', re.M)
THREAD = re.compile(r'^Thread TS:\s*(\d{10}\.\d{6})\b', re.M)
AUTHOR = re.compile(r'^From: [^\n]*?\(ID: ([BUW][A-Z0-9]+)\)(?:[ \t]+\[BOT\])?[ \t]*$', re.M)


def quote(block):
    return '\n'.join(line.removeprefix('>').removeprefix(' ') for line in block.splitlines()
                     if line.startswith('>')).strip()


def search_page(data):
    content = data.get('results')
    if not isinstance(content, str):
        raise ValueError('Search response missing.')
    headings = list(HEADER.finditer(content))
    if not headings and '\nNo results found.\n' not in content:
        raise ValueError('Unrecognized search page.')
    rows = []
    for i, h in enumerate(headings):
        block = content[h.end():headings[i+1].start() if i+1 < len(headings) else len(content)]
        fields, marker, body = block.partition('\nText:')
        channel, author, ts, link = (pattern.search(fields) for pattern in (CHANNEL, AUTHOR, STAMP, LINK))
        if not (marker and channel and author and ts and link):
            raise ValueError('Search page contains an unbound message.')
        channel, ts = channel[1], ts[1]
        url = urlsplit(link[1])
        if (url.scheme != 'https' or not url.hostname or not url.hostname.endswith('.slack.com') or
                url.username or url.path != f'/archives/{channel}/p{ts.replace(".", "")}'):
            raise ValueError('Search result permalink disagrees with its identity.')
        root = parse_qs(url.query).get('thread_ts', [''])[0]
        if root and (not MESSAGE_TS.fullmatch(root) or root > ts):
            raise ValueError('Invalid search thread identity.')
        count = REPLIES.search(fields)
        body_text = quote(body)
        rows.append({'channel': channel, 'ts': ts, 'user': author[1], 'text': body_text,
                     'url': link[1], 'root': root or (ts if count and int(count[1]) else None),
                     'native_body': False, 'clipped': not body_text or body_text.endswith(('…', '...'))})
    return rows


def history_page(data, channel, owner):
    content = data.get('messages')
    if data.get('owner_id') != owner or not isinstance(content, str):
        raise ValueError('Channel history or account unavailable.')
    if not re.match(rf'^Channel:[^\n]*\({re.escape(channel)}\)\s*\n', content):
        raise ValueError('Channel history is not bound to the requested channel.')
    headings = list(HISTORY_HEADER.finditer(content))
    if len(headings) != len(HISTORY_TS.findall(content)):
        raise ValueError('Channel history contains an unbound message.')
    if not headings and content.split('\n', 1)[1].strip():
        raise ValueError('Unrecognized empty channel response.')
    rows = []
    for i, h in enumerate(headings):
        block = content[h.end():headings[i+1].start() if i+1 < len(headings) else len(content)]
        ts, root, replies = HISTORY_TS.search(block), THREAD.search(block), REPLIES.search(block)
        if ts is None:
            raise ValueError('Channel history missing a timestamp.')
        rows.append({'channel': channel, 'ts': ts[1], 'user': h[1], 'text': quote(block),
                     'root': root[1] if root else ts[1] if replies and int(replies[1]) else None,
                     'native_body': False, 'clipped': not quote(block) or quote(block).endswith(('...', '…'))})
    return rows


def pages(fetch, decode, terminal, *, max_pages, params, accept, checkpoint=None):
    """Save only validated pages. A retry resumes this exact query and fixed cutoff."""
    path = (checkpoint / (sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()+'.json')
            if checkpoint else None)
    prior = read(path, {}) if path else {}
    rows, seen, cursor = prior.get('rows', []), set(prior.get('seen', [])), prior.get('cursor')
    count = prior.get('pages', 0)
    if prior.get('terminal'):
        return rows, 'terminal', count
    for _ in range(max_pages):
        try:
            data = fetch({**params, **({'cursor': cursor} if cursor else {})})
            if cursor and data.get('error') in ('invalid_cursor','expired_cursor'):
                # Preserve the earlier rows as unconfirmed until a fresh traversal agrees.
                if path and not prior.get('restarted'):
                    save(path, {'restarted': True, 'previous_rows': rows})
                return rows, 'expired_cursor', count
            new_rows = decode(data)
            if not all(accept(row) for row in new_rows):
                return rows, 'wrong_scope', count+1
            ended, next_cursor = terminal(data)
            if next_cursor and (not isinstance(next_cursor, str) or next_cursor in seen):
                return rows, 'capped', count+1
        except (OSError, TimeoutError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
            return rows, 'unverified', count+1
        count += 1
        rows.extend(new_rows)
        if not ended and not next_cursor:
            return rows, 'capped', count
        cursor = next_cursor
        if cursor:
            seen.add(cursor)
        if ended and prior.get('previous_rows'):
            versions = {(r['channel'], r['ts']): r for r in rows}
            missing = [r for r in prior['previous_rows'] if versions.get((r['channel'], r['ts'])) != r]
            if missing:
                return rows+missing, 'restart_conflict', count
        if path:
            save(path, {'rows': rows, 'pages': count, 'cursor': cursor, 'seen': sorted(seen),
                        'terminal': ended, 'restarted': prior.get('restarted',False),
                        'previous_rows': prior.get('previous_rows',[])})
        if ended:
            return rows, 'terminal', count
    return rows, 'continuation' if path and cursor else 'capped', count


def combine(old, row):
    """Keep contradictory observations visible and never erase usable text with an empty body."""
    if not old:
        return row
    native = row.get('native_body') is True
    duplicate = native and old.get('native_body')
    conflict = (old.get('index_conflict') or row.get('index_conflict') or
                old.get('user') != row.get('user') or
                old.get('root') and row.get('root') and old['root'] != row['root'] or
                old.get('text') != row.get('text') and not (native and old.get('clipped')
                                                           and row.get('text') and not duplicate) or
                duplicate and any(old.get(k) != row.get(k) for k in ('files','edited','attachment_context')))
    result = {**old, **row, 'root': row.get('root') or old.get('root'),
              'index_conflict': bool(conflict)}
    if conflict:
        evidence = list(old.get('conflicting_observations', []))
        for item in (old,row):
            observed = {k:item.get(k) for k in ('root','user','text','edited','files','attachment_context','native_body')}
            if observed not in evidence:
                evidence.append(observed)
        result.update(conflicting_observations=evidence, clipped=True)
        if not row.get('text') and old.get('text'):
            result.update(text=old['text'], user=old['user'], native_body=old.get('native_body',False))
    return result


def formatted_end(data, phrase):
    info = data.get('pagination_info', '')
    if not isinstance(info, str):
        raise ValueError('Unrecognized pagination.')
    cursor = CURSOR.search(info)
    end = info.strip().startswith(phrase)
    if end and cursor:
        raise ValueError('Conflicting Slack continuation and terminal markers.')
    return end, cursor[1] if cursor else None


def search_windows(fetch, start, end, query, *, channels=(), max_pages=8, max_depth=12, checkpoint=None, owner=None):
    """Split nonterminal pages only. The inclusive provider bounds overlap by a second."""
    def decode(data):
        if owner and data.get('owner_id', owner) != owner:
            raise ValueError('Search account mismatch.')
        return search_page(data)
    rows, receipts = {}, []
    allowed = set(channels)
    todo = [(start, end, 0)]
    while todo:
        left, right, depth = todo.pop()
        observed, state, count = pages(
            fetch, decode, lambda d: formatted_end(d, 'End of results'),
            max_pages=max_pages, checkpoint=checkpoint, accept=lambda r: not allowed or r['channel'] in allowed,
            params={'after': str(left), 'before': str(right), 'limit': 20, 'include_bots': True,
                    'sort': 'timestamp', 'sort_dir': 'asc', 'response_format': 'detailed',
                    'content_types': 'messages', 'include_context': False, **query})
        for row in observed:
            clock = Decimal(row['ts'])
            if left <= clock < right:
                key = (row['channel'], row['ts'])
                rows[key] = combine(rows.get(key), row)
        if state == 'capped' and right-left > 1 and depth < max_depth:
            middle = (left+right)//2
            todo.extend(((middle, right, depth+1), (left, middle, depth+1)))
            state = 'split'
        receipts.append({'start': left, 'end': right, 'state': state, 'pages': count, 'rows': len(observed)})
    return list(rows.values()), receipts


def exact_thread(data, channel, root, owner):
    packet = data.get('slack_data', {})
    if (data.get('owner_id') != owner or packet.get('schema_version') != 1 or packet.get('ok') is not True or
            packet.get('channel_id') != channel or packet.get('message_ts') != root):
        raise ValueError('Thread result is not bound to the requested root.')
    rows = []
    for item in packet['messages']:
        ts, ref = item['ts'], item.get('message_reference')
        if (not MESSAGE_TS.fullmatch(ts) or ts < root or ref != f'slack:{channel}:{root}:{ts}' or
                (ts != root and item.get('thread_ts') != root)):
            raise ValueError('Thread result contains a foreign message.')
        if not isinstance(item.get('text'), str) or not isinstance(item.get('user'), str) or not item['user']:
            raise ValueError('Incomplete thread entry.')
        rows.append({'channel': channel, 'ts': ts, 'root': root, 'user': item['user'],
                     'clipped': not item['text'].strip(),
                     'text': item['text'], 'edited': item.get('edited'), 'files': item.get('files'),
                     'attachment_context': item.get('attachment_context'), 'native_body': True})
    return rows


def thread_end(data):
    packet = data['slack_data']
    cursor = packet.get('response_metadata', {}).get('next_cursor')
    return packet.get('has_more') is False and not cursor, cursor


def scan(call, owner, left, right, channels, roots=(), *, max_pages=8, checkpoint=None):
    inventory, discovered, history = {}, [], []
    channels = tuple(sorted(set(channels)))
    roots = tuple(sorted(set(roots)))
    if checkpoint:
        signature = sha256(json.dumps([owner,left,right,channels,roots]).encode()).hexdigest()
        checkpoint = Path(checkpoint)/signature
        save(checkpoint/'scope.json',{'owner_id':owner,'start':left,'end':right,'channels':channels,'roots':roots})
    for label, filters, expected in (
        ('direct_and_group_dms', {'channel_types': 'im,mpim'}, ()),
        ('direct_and_group_dm_replies', {'channel_types': 'im,mpim', 'filters': 'is:thread'}, ()),
        ('verified_user_tag', {'filters': f'to:<@{owner}>'}, ()),
        ('deal_channel_indexed_replies', {'filters': 'is:thread ' + ' '.join(f'in:<#{c}>' for c in channels)}, channels),
    ):
        if label == 'deal_channel_indexed_replies' and not channels:
            continue
        rows, shards = search_windows(lambda args: call('slack_search_public_and_private', args),
                                     left, right, filters, channels=expected, max_pages=max_pages,
                                     checkpoint=checkpoint, owner=owner)
        discovered.append({'lane': label, 'shards': shards})
        for row in rows:
            key = (row['channel'], row['ts'])
            inventory[key] = combine(inventory.get(key),row)
    for channel in channels:
        rows, state, count = pages(lambda args: call('slack_read_channel', args),
                                   lambda d: history_page(d, channel, owner),
                                   lambda d: formatted_end(d, 'There are no more messages available.'),
                                   max_pages=max_pages, checkpoint=checkpoint, accept=lambda row: row['channel'] == channel,
                                   params={'channel_id': channel, 'oldest': f'{left}.000000',
                                           'latest': f'{right}.000000', 'limit': 100, 'response_format': 'detailed'})
        history.append({'channel': channel, 'state': state, 'pages': count, 'rows': len(rows)})
        for row in rows:
            if left <= Decimal(row['ts']) < right:
                key = (channel, row['ts'])
                inventory[key] = combine(inventory.get(key),row)
                if inventory[key].get('index_conflict') or inventory[key].get('clipped'):
                    history[-1]['evidence_pending'] = True
    # Read only new replies. An older parent may be absent from a bounded thread read.
    all_roots = set(roots) | {(r['channel'], r['root']) for r in inventory.values() if r['root']}
    threads = []
    if checkpoint:
        save(checkpoint/'roots.json',{'roots':sorted(all_roots)})
    by_root = {}
    for key, item in inventory.items():
        if item.get('root'):
            by_root.setdefault((item['channel'],item['root']),set()).add(key)
    for channel, root in sorted(all_roots):
        rows, state, count = pages(lambda args: call('slack_read_thread', args),
                                   lambda d: exact_thread(d, channel, root, owner), thread_end,
                                   max_pages=max_pages, checkpoint=checkpoint, accept=lambda row: row['channel'] == channel,
                                   params={'channel_id': channel, 'message_ts': root, 'limit': 100,
                                           'oldest': f'{left}.000000', 'latest': f'{right}.000000',
                                           'include_structured_content': True})
        keys = {(channel, r['ts']) for r in rows}
        expected = by_root.get((channel,root),set())
        if left <= Decimal(root) < right:
            expected.add((channel, root))
        if state == 'terminal' and not expected <= keys:
            state = 'missing_expected_message'
        threads.append({'channel': channel, 'root': root, 'state': state, 'pages': count, 'rows': len(keys)})
        for row in rows:
            if left <= Decimal(row['ts']) < right:
                key = (channel, row['ts'])
                inventory[key] = combine(inventory.get(key),row)
                if inventory[key].get('index_conflict') or inventory[key].get('clipped'):
                    threads[-1]['evidence_pending'] = True
                    if threads[-1]['state'] == 'terminal':
                        threads[-1]['state'] = 'evidence_conflict'
    return {
        'evidence_pending': sorted(f"{r['channel']}:{r['ts']}" for r in inventory.values()
                                   if r.get('index_conflict') or r.get('clipped')),
        'start': left, 'end_exclusive': right, 'owner_id': owner, 'discovery': discovered,
        'deal_channel_histories': history, 'threads': threads,
        'messages': sorted(inventory.values(), key=lambda row: (row['channel'], row['root'] or row['ts'], row['ts'])),
        'limits': ['Indexed discovery covers returned searchable messages only.',
                   'Channel history covers exact native history for this root window.',
                   'Thread replies are read within the requested window. Older context and unavailable media can be checked separately.',
                   'Terminal transport is separate from action decisions, attachment review and final closeout.'],
    }


def aware(value):
    dt = datetime.fromisoformat(value)
    if dt.utcoffset() is None:
        raise ValueError('Use a timestamp with a time zone.')
    return dt


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--email', required=True)
    parser.add_argument('--run', help='Active review ID for budget and exact read recovery')
    parser.add_argument('--start', required=True)
    parser.add_argument('--end', required=True)
    parser.add_argument('--scope', type=Path, required=True, help='Private JSON with exact channels and optional roots.')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seconds', type=int, default=105)
    parser.add_argument('--max-pages', type=int, default=8)
    args = parser.parse_args()
    folder = Path.cwd().resolve()
    reports = (folder/'reports').resolve()
    if not args.output.resolve().is_relative_to(reports):
        parser.error('Save Slack evidence only under this workspace’s private reports directory.')
    scope = read(args.scope, {})
    channels, roots = scope.get('channels'), scope.get('roots', [])
    if (not isinstance(channels, list) or any(not CHANNEL_ID.fullmatch(c) for c in channels) or
            not isinstance(roots, list) or any(not isinstance(r, list) or len(r) != 2 or
            not CHANNEL_ID.fullmatch(r[0]) or not MESSAGE_TS.fullmatch(r[1]) for r in roots)):
        parser.error('Provide exact verified channel and optional channel/root IDs.')
    start, end = aware(args.start), aware(args.end)
    if (not start < end <= start + timedelta(days=8) or end > datetime.now(timezone.utc) or
            start.microsecond or end.microsecond or not 2 <= args.seconds <= 180 or not 1 <= args.max_pages <= 20):
        parser.error('Provide a past, whole-second window of up to eight days and a bounded read budget.')
    binary = cli_binary()
    if not binary:
        parser.error('Signed-in Codex command unavailable.')
    begun = monotonic()
    calls = 0
    identity={}
    if args.run:
        from review_reads import SlackPages
        from manager_policy import source_enabled
        import automation_preferences
        def enabled(profile):
            identity=profile.get('identity',{})
            return (identity.get('verified') is True and
                    str(identity.get('email','')).casefold()==args.email.casefold() and
                    source_enabled(profile,'slack') and
                    automation_preferences.state(profile)['features']['slack_action_capture'] is True)
        import review_budget
        profile=read(folder/'workspace/profile.json',{})
        if not enabled(profile):
            parser.error('Slack source is not authorized for recurring review.')
        identity=profile.get('identity',{})
        owner_id=identity.get('slack_id') or profile.get('edition',{}).get('slack_id')
        workspace=identity.get('slack_workspace_id')
        def authorized():
            current=read(folder/'workspace/profile.json',{})
            return (enabled(current) and all(current.get(k)==profile.get(k) for k in
                    ('identity','edition','schedules','read_requests')))
        permit=review_budget.receipt(folder/'workspace/personal','open',args.run,
                                     lane='slack',kind='reconcile',route='local')
        if not permit['admitted']:
            parser.error('Slack reconciliation is outside the active review budget.')
        args.seconds=min(args.seconds,permit['timeout_ms']/1000)
        def finish(state,reason=None):
            review_budget.receipt(folder/'workspace/personal','finish',args.run,
                                  ticket=permit['ticket'],state=state,reason=reason)
    with AppServer(binary, folder) as client:
        thread = client.start_thread(canary=True)
        if args.run and not authorized():
            finish('blocked','permission')
            parser.error('Slack approval changed.')
        owner = (slack_identity(client,thread,args.email,workspace=workspace,expected_owner=owner_id)
                 if args.run else slack_identity(client,thread,args.email))
        if (not owner or scope.get('owner_id', owner) != owner or
                str(scope.get('owner_email', args.email)).casefold() != args.email.casefold()):
            if args.run:
                finish('blocked','sign_in')
            parser.error('The Slack connector account did not match the requested scope.')

        def invoke(tool, inputs, timeout):
            nonlocal calls
            if timeout<=0:
                raise TimeoutError('Slack discovery budget expired.')
            calls += 1
            return client.call('mcpServer/tool/call', {'threadId': thread, 'server': 'codex_apps',
                               'tool': 'slack.'+tool, 'arguments': inputs}, timeout=timeout)

        if args.run:
            reader=SlackPages(folder/'workspace/personal',args.run,begun+args.seconds,
                              invoke,authorized=authorized)
        else:
            reader=lambda tool,inputs:invoke(tool,inputs,min(12,begun+args.seconds-monotonic()))

        def call(tool, inputs):
            return payload(reader(tool,inputs))

        result = scan(call, owner, int(start.timestamp()), int(end.timestamp()), channels,
                      [tuple(r) for r in roots], max_pages=args.max_pages,
                      checkpoint=args.output.with_suffix('.pages'))
    if args.run:
        if not authorized():
            finish('blocked','permission')
            parser.error('Slack approval changed while running.')
        incomplete=(result['evidence_pending'] or
                    any(r['state'] not in ('terminal','split') for group in result['discovery'] for r in group['shards'])
                    or any(r['state']!='terminal' for r in result['deal_channel_histories']+result['threads']))
    result.update(elapsed_seconds=round(monotonic()-begun, 3), native_calls=calls+1, model_turns=0)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save(args.output, result)
    if args.run:
        if incomplete:
            cause=reader.halt if reader.halt in ('timeout','transient') else 'unverified'
            finish('partial',cause)
        else:
            finish('completed')
    print(json.dumps({'elapsed_seconds': result['elapsed_seconds'], 'native_calls': calls+1, 'model_turns': 0,
                      'messages': len(result['messages']), 'evidence_pending':len(result['evidence_pending']),
                      'search_pending': sum(
                          row['state'] not in ('terminal', 'split') for group in result['discovery'] for row in group['shards']),
                      'channel_histories_pending': sum(h['state'] != 'terminal' for h in result['deal_channel_histories']),
                      'threads_pending': sum(t['state'] != 'terminal' for t in result['threads']),
                      'proof_sha256': sha256(args.output.read_bytes()).hexdigest(), 'artifact': str(args.output)}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
