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
                     'native_body': False})
    return rows


def pages(fetch, decode, terminal, *, max_pages, params, accept):
    rows, seen, cursor = [], set(), None
    for index in range(1, max_pages+1):
        try:
            data = fetch({**params, **({'cursor': cursor} if cursor else {})})
            new_rows = decode(data)
            if not all(accept(row) for row in new_rows):
                return rows, 'wrong_scope', index
            rows.extend(new_rows)
            ended, cursor = terminal(data)
        except (OSError, TimeoutError, RuntimeError, ValueError, TypeError, KeyError, AttributeError):
            return rows, 'unverified', index
        if ended:
            return rows, 'terminal', index
        if not cursor or cursor in seen:
            return rows, 'capped', index
        seen.add(cursor)
    return rows, 'capped', max_pages


def formatted_end(data, phrase):
    info = data.get('pagination_info', '')
    if not isinstance(info, str):
        raise ValueError('Unrecognized pagination.')
    cursor = CURSOR.search(info)
    return info.strip().startswith(phrase) and not cursor, cursor[1] if cursor else None


def search_windows(fetch, start, end, query, *, channels=(), max_pages=8, max_depth=12):
    """Split nonterminal pages only. The inclusive provider bounds overlap by a second."""
    rows, receipts = {}, []
    allowed = set(channels)
    todo = [(start, end, 0)]
    while todo:
        left, right, depth = todo.pop()
        observed, state, count = pages(
            fetch, search_page, lambda d: formatted_end(d, 'End of results'),
            max_pages=max_pages, accept=lambda r: not allowed or r['channel'] in allowed,
            params={'after': str(left), 'before': str(right), 'limit': 20, 'include_bots': True,
                    'sort': 'timestamp', 'sort_dir': 'asc', 'response_format': 'detailed',
                    'content_types': 'messages', 'include_context': False, **query})
        for row in observed:
            clock = Decimal(row['ts'])
            if left <= clock < right:
                key = (row['channel'], row['ts'])
                # Preserve prior thread pointers if a second search surface omits them.
                old = rows.get(key)
                if old and (row['user'], row['text'], row['root'] or old['root']) != (old['user'], old['text'], old['root'] or row['root']):
                    row = {**row, 'index_conflict': True}
                if old:
                    row['root'] = row['root'] or old['root']
                    row['index_conflict'] = bool(row.get('index_conflict') or old.get('index_conflict'))
                rows[key] = row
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
        rows.append({'channel': channel, 'ts': ts, 'root': root, 'user': item['user'],
                     'text': item['text'], 'edited': item.get('edited'), 'files': item.get('files'),
                     'attachment_context': item.get('attachment_context'), 'native_body': True})
    return rows


def thread_end(data):
    packet = data['slack_data']
    cursor = packet.get('response_metadata', {}).get('next_cursor')
    return packet.get('has_more') is False and not cursor, cursor


def scan(call, owner, left, right, channels, roots=(), *, max_pages=8):
    inventory, discovered, history = {}, [], []
    channels = tuple(sorted(set(channels)))
    for label, filters, expected in (
        ('direct_and_group_dms', {'channel_types': 'im,mpim'}, ()),
        ('verified_user_tag', {'filters': f'to:<@{owner}>'}, ()),
        ('deal_channel_indexed_replies', {'filters': 'is:thread ' + ' '.join(f'in:<#{c}>' for c in channels)}, channels),
    ):
        if label == 'deal_channel_indexed_replies' and not channels:
            continue
        rows, shards = search_windows(lambda args: call('slack_search_public_and_private', args),
                                     left, right, filters, channels=expected, max_pages=max_pages)
        discovered.append({'lane': label, 'shards': shards})
        for row in rows:
            key = (row['channel'], row['ts'])
            prior = inventory.get(key, {})
            if prior:
                row['root'] = row['root'] or prior['root']
                if (prior.get('index_conflict') or prior['user'] != row['user'] or
                        prior['text'] != row['text'] or (prior['root'] and prior['root'] != row['root'])):
                    row['index_conflict'] = True
            inventory[key] = row
    for channel in channels:
        rows, state, count = pages(lambda args: call('slack_read_channel', args),
                                   lambda d: history_page(d, channel, owner),
                                   lambda d: formatted_end(d, 'There are no more messages available.'),
                                   max_pages=max_pages, accept=lambda row: row['channel'] == channel,
                                   params={'channel_id': channel, 'oldest': f'{left}.000000',
                                           'latest': f'{right}.000000', 'limit': 100, 'response_format': 'detailed'})
        history.append({'channel': channel, 'state': state, 'pages': count, 'rows': len(rows)})
        for row in rows:
            if left <= Decimal(row['ts']) < right:
                key = (channel, row['ts'])
                indexed = inventory.get(key, {})
                conflict = bool(indexed.get('root') and row['root'] and indexed['root'] != row['root'])
                inventory[key] = {**indexed, **row, 'root': row['root'] or indexed.get('root'),
                                  'index_conflict': conflict or bool(indexed.get('index_conflict'))}
    # Hydrate only verified roots, once per channel, across all search partitions.
    all_roots = set(roots) | {(r['channel'], r['root']) for r in inventory.values() if r['root']}
    threads = []
    for channel, root in sorted(all_roots):
        rows, state, count = pages(lambda args: call('slack_read_thread', args),
                                   lambda d: exact_thread(d, channel, root, owner), thread_end,
                                   max_pages=max_pages, accept=lambda row: row['channel'] == channel,
                                   params={'channel_id': channel, 'message_ts': root, 'limit': 100,
                                           'latest': f'{right}.000000', 'include_structured_content': True})
        keys = {(channel, r['ts']) for r in rows}
        expected = {key for key, item in inventory.items() if key[0] == channel and item.get('root') == root}
        if state == 'terminal' and ((channel, root) not in keys or not expected <= keys):
            state = 'missing_expected_message'
        threads.append({'channel': channel, 'root': root, 'state': state, 'pages': count, 'rows': len(keys)})
        for row in rows:
            if Decimal(row['ts']) < right:
                key = (channel, row['ts'])
                source = inventory.get(key, {})
                disagreement = bool(source.get('root') and source['root'] != root)
                inventory[key] = {**source, **row, 'index_conflict': disagreement, 'clipped': False}
    return {
        'start': left, 'end_exclusive': right, 'owner_id': owner, 'discovery': discovered,
        'deal_channel_histories': history, 'threads': threads,
        'messages': sorted(inventory.values(), key=lambda row: (row['channel'], row['root'] or row['ts'], row['ts'])),
        'limits': ['Indexed discovery covers returned searchable messages only.',
                   'Channel history covers exact native history for this root window.',
                   'Known and discovered old roots are hydrated. Undiscovered older roots and media still need coverage.',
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
    with AppServer(binary, folder) as client:
        thread = client.start_thread(canary=True)
        owner = slack_identity(client, thread, args.email)
        if not owner:
            parser.error('The Slack connector account did not match the requested email.')

        def call(tool, inputs):
            nonlocal calls
            remaining = args.seconds - (monotonic() - begun)
            if remaining <= 0:
                raise TimeoutError('Slack discovery budget expired.')
            calls += 1
            return payload(client.call('mcpServer/tool/call', {'threadId': thread, 'server': 'codex_apps',
                           'tool': 'slack.'+tool, 'arguments': inputs}, timeout=min(12, remaining)))

        result = scan(call, owner, int(start.timestamp()), int(end.timestamp()), channels,
                      [tuple(r) for r in roots], max_pages=args.max_pages)
    result.update(elapsed_seconds=round(monotonic()-begun, 3), native_calls=calls+1, model_turns=0)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save(args.output, result)
    print(json.dumps({'elapsed_seconds': result['elapsed_seconds'], 'native_calls': calls+1, 'model_turns': 0,
                      'messages': len(result['messages']), 'search_pending': sum(
                          row['state'] not in ('terminal', 'split') for group in result['discovery'] for row in group['shards']),
                      'channel_histories_pending': sum(h['state'] != 'terminal' for h in result['deal_channel_histories']),
                      'threads_pending': sum(t['state'] != 'terminal' for t in result['threads']),
                      'proof_sha256': sha256(args.output.read_bytes()).hexdigest(), 'artifact': str(args.output)}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
