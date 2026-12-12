import unittest

import sys
from pathlib import Path as _AppPath
sys.path.insert(0, str(_AppPath(__file__).resolve().parents[1] / 'app'))

from slack_daily_scan import scan, search_windows

START = 1797000000
CHANNEL = 'C012ABCDEF'
OWNER = 'U01OWNER'
ROOT = '1796999998.000001'
REPLY = '1797000005.000001'


def search_result(*rows, end=True):
    result = '# Search Results\n'
    if not rows:
        result += '\nNo results found.\n'
    for index, (ts, root) in enumerate(rows, 1):
        suffix = f'?thread_ts={root}&cid={CHANNEL}' if root else ''
        result += (
            f'\n### Result {index} of {len(rows)}\nChannel: Group DM (ID: {CHANNEL})\n'
            f'From: (ID: U00)  [BOT]\nMessage_ts: {ts}\n'
            f'Permalink: [link](https://test.slack.com/archives/{CHANNEL}/p{ts.replace(".", "")}{suffix})\n'
            'Text: \n> Visible text\n'
        )
    return {'results': result, 'pagination_info': 'End of results' if end else 'No pagination evidence'}


def native_thread(*timestamps):
    return {'owner_id': OWNER, 'slack_data': {'schema_version': 1, 'channel_id': CHANNEL,
            'message_ts': ROOT, 'ok': True, 'has_more': False, 'messages': [
                {'ts': ts, 'user': 'U01MEMBER', 'text': 'Full message body', 'files': [],
                 'thread_ts': ROOT if ts != ROOT else '', 'message_reference': f'slack:{CHANNEL}:{ROOT}:{ts}'}
                for ts in timestamps]}}


class SlackDailyScanTest(unittest.TestCase):
    def test_cap_splits_and_keeps_boundary_once(self):
        mid = '1797000005.000000'

        def fetch(params):
            a, b = int(params['after']), int(params['before'])
            if b - a > 5:
                return search_result((mid, ROOT), end=False)
            return search_result((mid, ROOT))

        rows, receipts = search_windows(fetch, START, START+10, {})
        self.assertEqual([p['state'] for p in receipts], ['split', 'terminal', 'terminal'])
        self.assertEqual([row['ts'] for row in rows], [mid])

    def test_old_root_is_hydrated_once_and_search_cannot_cover_native_history(self):
        thread_reads = []

        def call(tool, params):
            if tool.endswith('search_public_and_private'):
                return search_result((REPLY, ROOT))
            if tool.endswith('read_channel'):
                return {'error': 'invalid_arguments'}
            thread_reads.append(params['message_ts'])
            return native_thread(ROOT, REPLY)

        result = scan(call, OWNER, START, START+10, [CHANNEL])
        self.assertEqual(thread_reads, [ROOT])
        self.assertEqual([r['ts'] for r in result['messages']], [ROOT, REPLY])
        self.assertTrue(all(r['native_body'] for r in result['messages']))
        self.assertEqual(result['deal_channel_histories'][0]['state'], 'unverified')

    def test_terminal_thread_that_loses_an_indexed_reply_is_partial(self):
        def call(tool, params):
            if tool.endswith('search_public_and_private'):
                return search_result((REPLY, ROOT))
            return native_thread(ROOT)

        result = scan(call, OWNER, START, START+10, [])
        self.assertEqual(result['threads'][0]['state'], 'missing_expected_message')

    def test_wrong_channel_or_account_stays_unverified(self):
        def call(tool, params):
            if tool.endswith('search_public_and_private'):
                return search_result()
            return {'owner_id': OWNER, 'messages': 'Channel: #wrong (C09OTHER)\n\n',
                    'pagination_info': 'There are no more messages available.'}

        self.assertEqual(scan(call, OWNER, START, START+30, [CHANNEL])[
                         'deal_channel_histories'][0]['state'], 'unverified')


if __name__ == '__main__':
    unittest.main()
