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
    def test_saved_query_resumes_ninth_page_after_process_restart(self):
        from tempfile import TemporaryDirectory
        calls = []

        def call(tool, params):
            if tool.endswith('search_public_and_private'):
                return search_result()
            page = int(params.get('cursor','0'))
            calls.append(page)
            if page == 8:
                return native_thread(REPLY)
            packet = native_thread(*(f'1796999998.{page*100+j:06d}' for j in range(1,101)))
            packet['slack_data'].update(has_more=True,response_metadata={'next_cursor':str(page+1)})
            return packet

        with TemporaryDirectory() as temp:
            first = scan(call, OWNER, START, START+10, [], [(CHANNEL,ROOT)],checkpoint=temp)
            self.assertEqual(first['threads'][0]['state'],'continuation')
            second = scan(call, OWNER, START, START+10, [], [(CHANNEL,ROOT)],checkpoint=temp)
            self.assertEqual(calls,list(range(9)))
            self.assertEqual(second['threads'][0]['state'],'terminal')
            self.assertEqual(len(second['messages']),801)
            self.assertEqual(second['messages'][-1]['ts'],REPLY)

    def test_conflicting_native_versions_preserve_both_and_block_clearance(self):
        def call(tool,params):
            if tool.endswith('search_public_and_private'):
                return search_result((REPLY,ROOT))
            packet = native_thread(ROOT,REPLY,REPLY)
            packet['slack_data']['messages'][-1].update(user='U99',text='')
            return packet
        data = scan(call,OWNER,START,START+10,[])
        self.assertEqual(data['threads'][0]['state'],'evidence_conflict')
        self.assertEqual(data['messages'][-1]['text'],'Full message body')
        self.assertGreaterEqual(len(data['messages'][-1]['conflicting_observations']),2)
        self.assertIn(f'{CHANNEL}:{REPLY}',data['evidence_pending'])

    def test_conflicting_empty_history_cannot_overwrite_visible_text(self):
        def call(tool,params):
            if tool.endswith('search_public_and_private'):
                return search_result((REPLY,None)) if 'to:' in params.get('filters','') else search_result()
            return {'owner_id':OWNER,'messages':f'Channel: #stage ({CHANNEL})\n\n=== Message from Alex (U99) ===\nMessage TS: {REPLY}\nText:\n',
                    'pagination_info':'There are no more messages available.'}
        data = scan(call,OWNER,START,START+10,[CHANNEL])
        self.assertEqual(data['messages'][0]['text'],'Visible text')
        self.assertTrue(data['messages'][0]['index_conflict'])
        self.assertTrue(data['deal_channel_histories'][0]['evidence_pending'])

    def test_hourly_wrong_map_and_contradictory_pagination_remain_open(self):
        from datetime import datetime,timezone
        import slack_fast
        class Client:
            def call(self,method,params,**kwargs):
                if 'in:' in params['arguments'].get('filters',''):
                    return {'structuredContent':search_result((REPLY,None))}
                data = search_result()
                data['pagination_info'] = 'End of results. Continue with cursor `more`.'
                return {'structuredContent':data}
        start,end=(datetime.fromtimestamp(START+i,timezone.utc) for i in (0,10))
        rows, coverage = slack_fast.discover(Client(),'fixture',OWNER,start,end,deal_channels=['COTHER'])
        self.assertEqual(rows,[])
        self.assertEqual(coverage['mapped_deal_channels'],'wrong_scope')
        self.assertNotIn('checked',coverage.values())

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
