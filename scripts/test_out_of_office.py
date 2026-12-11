import copy
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import ooo
import ooo_browser_runner as browser_runner
import ooo_holidays
import ooo_portable

NOW = datetime(2026,12,10,19,tzinfo=timezone.utc)
CONFIG = {'timezone':'America/New_York','manager':'The Manager','shared_calendar':'Vacation calendar',
          'shared_calendar_id':'vacation@example.test','email':'person@example.test','name':'Test Person',
          'segment':'MM','team':'Team Example'}
BLANK = {'status_text':'','status_emoji':'','status_expiration':0}


class Fake:
    def __init__(self):
        self.events = {}
        self.slack = dict(BLANK)
        self.gmail = {'enableAutoReply':False}
        self.caps = dict.fromkeys(ooo.TARGETS,True)
        self.writes = []
        self.create_uncertain = False
        self.slack_uncertain = False

    def capabilities(self):
        return self.caps

    def read_calendar(self, calendar, key):
        return copy.deepcopy(self.events.get((calendar,key)))

    def create_calendar(self, calendar, payload):
        self.writes.append(('create',calendar,payload['id']))
        self.events[(calendar,payload['id'])] = {**copy.deepcopy(payload),'etag':'etag1','status':'confirmed'}
        if self.create_uncertain:
            self.create_uncertain = False
            raise TimeoutError('Write happened before the network response failed.')

    def delete_calendar(self, calendar, key, tag):
        self.writes.append(('delete',calendar,key))
        assert self.events[(calendar,key)]['etag']==tag
        del self.events[(calendar,key)]

    def update_calendar(self, calendar, payload, tag):
        key = payload['id']
        assert self.events[(calendar,key)]['etag']==tag
        self.writes.append(('update',calendar,key))
        self.events[(calendar,key)] = {**payload,'etag':'etag2','status':'confirmed'}

    def read_slack(self):
        return {'status_text':self.slack['status_text']} if self.slack_uncertain else self.slack.copy()

    def set_slack(self, patch):
        self.writes.append(('slack',patch))
        self.slack = patch.copy()
        return self.read_slack()

    def read_gmail(self):
        return self.gmail.copy()

    def set_gmail(self, patch):
        self.writes.append(('gmail',patch))
        self.gmail.update(patch)


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.provider = Fake()
        self.body = {'action':'save','idempotency_key':'test-draft-authored-once','start_date':'2027-01-04','end_date':'2027-01-31',
                     'all_day':True,'special':'Vacation','title':'Out of office','contact':'The Manager','slack_text':'Away through January 31.',
                     'gmail_enabled':True,'gmail_subject':'Out of office','gmail_message':'For urgent help contact The Manager.',
                     'gmail_audience':'internal'}

    def test_portable_settings_require_matching_account_and_only_verified_defaults(self):
        profile = {'identity':{'verified':False,'email':CONFIG['email']},'organization':
                   {'timezone':CONFIG['timezone'],'manager':{'name':'Unverified'}}}
        self.assertIsNone(ooo_portable.settings(profile,self.folder))
        profile['identity']['verified'] = True
        receipt = self.folder/'ooo-connections.json'
        receipt.write_text(json.dumps({**CONFIG,'email':'other@example.test','verified':True}))
        self.assertFalse(ooo_portable.settings(profile,self.folder)['shared_calendar_id'])
        self.assertFalse(ooo_portable.settings(profile,self.folder)['manager'])
        receipt.write_text(json.dumps({**CONFIG,'verified':True}))
        self.assertEqual(ooo_portable.settings(profile,self.folder)['shared_calendar_id'],CONFIG['shared_calendar_id'])
        self.assertEqual(ooo_portable.settings(profile,self.folder)['manager'],CONFIG['manager'])

    def update(self, body=None, at=NOW):
        return ooo.update(self.folder, CONFIG, self.body if body is None else body,self.provider,observed=at)

    def state(self,at=NOW):
        return ooo.state(self.folder,CONFIG,self.provider,observed=at)

    def act(self, entry, action):
        return self.update({'action':action,'id':entry['id'],'revision':entry['revision'],**({'confirmed':True} if action=='delete' else {})})

    def test_all_day_google_settings_and_exact_gmail(self):
        entry, = self.update()['entries']
        primary,shared = self.provider.events.values()
        self.assertEqual(primary['visibility'],'private')
        self.assertEqual(primary['eventType'],'outOfOffice')
        self.assertEqual(primary['outOfOfficeProperties']['autoDeclineMode'],'declineAllConflictingInvitations')
        self.assertEqual(primary['start']['dateTime'],'2027-01-04T00:00:00-05:00')
        self.assertEqual(primary['end']['dateTime'],'2027-02-01T00:00:00-05:00')
        self.assertEqual(shared['summary'],'PTO/Test Person/MM/Team Example')
        self.assertEqual(shared['start'],{'date':'2027-01-04'})
        self.assertEqual(shared['end'],{'date':'2027-02-01'})
        self.assertEqual(entry['steps']['slack']['status'],'scheduled')
        self.assertEqual(entry['steps']['gmail']['status'],'scheduled')
        self.assertEqual(entry['gmail_dates'],{'first_day':'2027-01-04','last_day':'2027-01-31'})
        self.assertEqual(self.provider.gmail['startTime'],ooo.milliseconds(ooo.clock(entry['starts_at'])))
        self.assertTrue(self.provider.gmail['restrictToDomain'])
        self.assertFalse(self.provider.gmail['restrictToContacts'])
        self.assertFalse(any(x[0]=='slack' for x in self.provider.writes))
        before = list(self.provider.writes)
        self.assertEqual(self.update()['entries'][0]['id'],entry['id'])
        self.assertEqual(before,self.provider.writes)

    def test_public_holiday_labels_respect_region_and_skip_observances(self):
        def item(title,begin,end,description):
            return {'summary':title,'start_date':begin,'end_date':end,'description':description,'status':'confirmed'}
        rows = [
            item('Christmas Eve','2026-12-24','2026-12-25','Observance'),
            item('Christmas Day (regional holiday)','2026-12-25','2026-12-26','Public holiday in Ontario and Quebec'),
            item('Boxing Day (regional holiday)','2026-12-26','2026-12-27','Public holiday in Ontario'),
        ]
        def holidays(country,province):
            found = {}
            ooo_holidays.collect(rows,date(2026,12,1),date(2027,1,1),found,country=country,province=province)
            return found
        self.assertEqual(holidays('CA','Ontario'),{'2026-12-25':{'Christmas Day'},'2026-12-26':{'Boxing Day'}})
        self.assertEqual(holidays('CA','Quebec'),{'2026-12-25':{'Christmas Day'}})
        self.assertEqual(holidays('CA',''),{'2026-12-25':{'Christmas Day'}})
        self.assertEqual(holidays('US',''),{})

    def test_selected_destinations_and_custom_title(self):
        self.provider.caps['shared'] = False
        body = {**self.body,'title':'Winter break','calendar_primary':False,'calendar_shared':True,
                'slack_enabled':False,'slack_text':'','gmail_enabled':False}
        del body['special']
        entry, = self.update(body)['entries']
        self.assertEqual(entry['title'],'Winter break')
        self.assertEqual(entry['calendar_titles']['primary'],'Winter break')
        self.assertEqual(entry['calendar_titles']['shared'],'Winter break/Test Person/MM/Team Example')
        self.assertEqual(entry['steps']['shared']['status'],'blocked')
        for destination in ('primary','slack','gmail'):
            self.assertEqual(entry['steps'][destination]['status'],'skipped')
        self.assertEqual(self.provider.writes,[])
        self.provider.caps['shared'] = True
        retried, = self.act(entry,'retry')['entries']
        self.assertEqual(retried['steps']['shared']['status'],'saved')
        self.assertEqual(len(self.provider.writes),1)
        self.assertEqual(self.provider.writes[0][:2],('create',CONFIG['shared_calendar_id']))
        self.assertEqual(next(iter(self.provider.events.values()))['summary'],'Winter break/Test Person/MM/Team Example')
        self.assertEqual(self.act(retried,'delete')['entries'],[])
        self.assertEqual([event[0] for event in self.provider.writes],['create','delete'])

    def test_rejects_past_dates_and_empty_destination_list(self):
        with self.assertRaisesRegex(ValueError,'today or later'):
            self.update({**self.body,'start_date':'2026-12-09'})
        with self.assertRaisesRegex(ValueError,'at least one destination'):
            self.update({**self.body,'calendar_primary':False,'calendar_shared':False,'slack_enabled':False,'gmail_enabled':False})
        self.assertEqual(self.provider.writes,[])

    def test_old_save_request_replays_without_destination_flags(self):
        entry, = self.update()['entries']
        data = ooo.load(self.folder)
        del data['entries'][entry['id']]['destinations']
        ooo.save(self.folder/ooo.FILE,data)
        before = list(self.provider.writes)
        self.assertEqual(self.update()['entries'][0]['id'],entry['id'])
        self.assertEqual(self.provider.writes,before)

    def test_browser_handoff_only_includes_blocked_selected_destinations(self):
        self.provider.caps = dict.fromkeys(ooo.TARGETS,False)
        body = {**self.body,'calendar_shared':False}
        entry, = self.update(body)['entries']
        self.assertEqual(entry['browser_targets'],['primary','gmail'])
        request = {'id':entry['id'],'revision':entry['revision']}
        handoff = ooo.browser_handoff(self.folder,CONFIG,request,self.provider,observed=NOW)
        plan = json.loads(handoff['prompt'].split('Saved plan:\n',1)[1])
        self.assertEqual(list(plan['destinations']),['primary','gmail'])
        self.assertEqual(plan['destinations']['primary']['auto_decline'],'New and existing meetings')
        self.assertEqual(plan['destinations']['gmail']['last_day'],'2027-01-31')
        self.assertEqual(self.state()['entries'],[entry])
        self.assertEqual(self.provider.writes,[])
        with self.assertRaisesRegex(ValueError,'entry changed'):
            ooo.browser_handoff(self.folder,CONFIG,{**request,'revision':0},self.provider,observed=NOW)

    def test_browser_handoff_does_not_widen_timed_gmail(self):
        self.provider.caps = dict.fromkeys(ooo.TARGETS,False)
        body = {**self.body,'all_day':False,'start_time':'13:30','end_time':'09:45',
                'calendar_primary':False,'calendar_shared':False,'slack_enabled':False}
        entry, = self.update(body)['entries']
        self.assertEqual(entry['browser_targets'],[])
        self.assertIn('specific times',entry['browser_note'])
        with self.assertRaisesRegex(ValueError,'specific times'):
            ooo.browser_handoff(self.folder,CONFIG,{'id':entry['id'],'revision':entry['revision']},self.provider,observed=NOW)
        self.assertEqual(self.provider.writes,[])

    def test_save_queues_only_unsupported_steps_and_browser_readback_is_independent(self):
        self.provider.caps.update(primary=False,gmail=False)
        args = self.folder,CONFIG,self.body,self.provider
        row, = ooo.update(*args,observed=NOW,queue_browser=True)['entries']
        self.assertEqual(row['steps']['primary']['status'],'browser_queued')
        self.assertEqual(row['steps']['shared']['status'],'saved')
        self.assertEqual(row['steps']['slack']['status'],'scheduled')
        self.assertFalse(row['can_delete'])
        self.assertFalse(row['can_retry'])
        claimed = ooo.claim_browser_job(self.folder,observed=NOW)
        job = claimed['browser_job']
        self.assertEqual(job['targets'],['primary','gmail'])
        self.assertIsNone(ooo.claim_browser_job(self.folder,observed=NOW))
        same, = ooo.update(*args,observed=NOW,queue_browser=True)['entries']
        self.assertEqual(same['browser_state'],'running')
        self.assertEqual(len(self.provider.writes),1)
        with self.assertRaisesRegex(ValueError,'current browser update'):
            self.act(row,'retry')
        ooo.finish_browser_job(self.folder,row['id'],job['id'],
                               {'gmail':{'detail':'Saved and verified in Gmail.','link':'https://mail.google.com/'}},
                               'Browser could not verify the primary calendar.')
        end, = self.state()['entries']
        self.assertEqual(end['steps']['gmail']['status'],'scheduled')
        self.assertEqual(end['steps']['gmail']['link'],'https://mail.google.com/')
        self.assertEqual(end['steps']['primary']['status'],'needs_attention')
        self.assertTrue(end['can_retry'])
        retry = {'action':'retry','id':row['id'],'revision':row['revision']}
        ooo.update(self.folder,CONFIG,retry,self.provider,observed=NOW,queue_browser=True)
        new_job = ooo.claim_browser_job(self.folder,observed=NOW)['browser_job']
        self.assertEqual(new_job['targets'],['primary'])
        self.assertNotEqual(new_job['id'],job['id'])
        ooo.finish_browser_job(self.folder,row['id'],job['id'],{},'Stale result')
        self.assertEqual(self.state()['entries'][0]['browser_state'],'running')

    def test_interrupted_browser_job_is_not_automatically_replayed(self):
        self.provider.caps = dict.fromkeys(ooo.TARGETS,False)
        row, = ooo.update(self.folder,CONFIG,self.body,self.provider,observed=NOW,queue_browser=True)['entries']
        ooo.claim_browser_job(self.folder,observed=NOW)
        later = NOW+ooo.BROWSER_LEASE+timedelta(seconds=1)
        self.assertIsNone(ooo.claim_browser_job(self.folder,observed=later))
        current, = self.state(later)['entries']
        self.assertEqual(current['steps']['shared']['status'],'needs_attention')
        self.assertTrue(current['can_retry'])
        self.assertFalse(current['can_delete'])
        self.assertEqual(current['id'],row['id'])
        self.assertEqual(self.provider.writes,[])

    def test_browser_receipt_requires_successful_tool_and_exact_provider_readback(self):
        entry = ooo.plan_from(CONFIG,self.body,NOW)
        entry['id'] = 'test-entry'
        readback = {'account':CONFIG['email'],'event_id':'browser-event','event_type':'outOfOffice',
                    'title':entry['title'],'calendar_id':'primary','visibility':'private',
                    'auto_decline_mode':'declineAllConflictingInvitations'}
        proof = {'job':'current-run','target':'primary','result':'saved','readback':readback}
        item = {'type':'mcpToolCall','server':'cua_repl','tool':'js','status':'completed',
                'result':{'content':[{'type':'text','text':browser_runner.MARKER+json.dumps(proof)}]}}
        receipts = {}
        job = {'id':'current-run','targets':['primary']}
        browser_runner.collect_receipts({**item,'server':'other'},job,receipts)
        self.assertEqual(receipts,{})
        browser_runner.collect_receipts(item,job,receipts)
        self.assertEqual(receipts,{'primary':proof})
        class Client:
            event = {**ooo.google_event(entry,'primary'),'id':'browser-event','etag':'tag1','status':'confirmed'}

            def tool(self,thread,name,args):
                return {'structuredContent':self.event}
        client = Client()
        self.assertIn('Verified',browser_runner.verify_receipt(client,'thread',entry,CONFIG,'primary',
                      {**proof,'result':'existing'})['detail'])
        client.event['start'] = {'dateTime':'2027-01-04T01:00:00-05:00'}
        self.assertIsNone(browser_runner.verify_receipt(client,'thread',entry,CONFIG,'primary',proof))

    def test_edit_updates_same_calendar_records_without_creating_duplicates(self):
        entry, = self.update()['entries']
        before = list(self.provider.events)
        edit = {**self.body,'action':'edit','id':entry['id'],'revision':entry['revision'],
                'idempotency_key':'test-edit-authored-once','title':'Updated time off',
                'start_date':'2027-01-05','end_date':'2027-01-25'}
        changed, = self.update(edit)['entries']
        self.assertEqual(changed['id'],entry['id'])
        self.assertEqual(changed['revision'],2)
        self.assertEqual(list(self.provider.events),before)
        self.assertEqual([item[0] for item in self.provider.writes].count('create'),2)
        self.assertEqual([item[0] for item in self.provider.writes].count('update'),2)
        self.assertEqual(self.provider.gmail['startTime'],ooo.gmail_settings(changed)['startTime'])
        calls = len(self.provider.writes)
        self.update(edit)
        self.assertEqual(len(self.provider.writes),calls)

    def test_read_only_edit_queues_original_records_preserving_native_ids(self):
        entry, = self.update()['entries']
        self.provider.caps.update(shared=False,primary=False)
        edit = {**self.body,'action':'edit','id':entry['id'],'revision':entry['revision'],
                'idempotency_key':'test-browser-edit-authored-once','title':'Updated time off'}
        state = ooo.update(self.folder,CONFIG,edit,self.provider,observed=NOW,queue_browser=True)
        self.assertEqual(len(state['entries']),1)
        saved = ooo.claim_browser_job(self.folder,observed=NOW)
        prompt = browser_runner.prompt(saved,CONFIG,saved['browser_job']['targets'])
        self.assertIn('update_existing_only',prompt)
        self.assertIn('Do not create or delete',prompt)
        self.assertEqual({x['ref']['event_id'] for x in saved['calendar_before_edit'].values()},
                         {key for _,key in self.provider.events})
        self.assertEqual([item[0] for item in self.provider.writes].count('create'),2)

    def test_unknown_calendar_result_is_checked_before_retry(self):
        self.provider.create_uncertain = True
        entry, = self.update()['entries']
        self.assertEqual(entry['steps']['primary']['status'],'failed')
        self.assertEqual(entry['steps']['shared']['status'],'saved')
        self.assertTrue(entry['can_retry'])
        before = list(self.provider.writes)
        restored, = self.act(entry,'retry')['entries']
        self.assertEqual(restored['steps']['primary']['status'],'saved')
        self.assertFalse(restored['can_retry'])
        self.assertEqual(before,self.provider.writes)

    def test_slack_fires_only_at_start_and_preserves_replacement(self):
        entry, = self.update()['entries']
        start,end = map(ooo.clock,(entry['starts_at'],entry['ends_at']))
        ooo.tick(self.folder,CONFIG,self.provider,observed=start)
        self.assertEqual(self.provider.slack['status_text'],self.body['slack_text'])
        self.assertEqual(self.provider.slack['status_expiration'],int(end.timestamp()))
        ooo.tick(self.folder,CONFIG,self.provider,observed=start)
        self.assertEqual(sum(action[0]=='slack' for action in self.provider.writes),1)
        replacement = {**BLANK,'status_text':'Set personally','status_emoji':':wave:'}
        self.provider.slack = replacement.copy()
        ooo.tick(self.folder,CONFIG,self.provider,observed=end)
        self.assertEqual(self.provider.slack,replacement)
        self.assertEqual(self.state(end)['entries'][0]['steps']['slack']['status'],'ended')
        entry, = self.state(end)['entries']
        self.assertEqual(self.act(entry,'delete')['entries'],[])
        self.assertEqual(self.provider.slack,replacement)

    def test_unverifiable_slack_update_is_not_repeated_or_cleared(self):
        entry, = self.update()['entries']
        start=ooo.clock(entry['starts_at'])
        self.provider.slack_uncertain=True
        ooo.tick(self.folder,CONFIG,self.provider,observed=start)
        entry, = self.state(start)['entries']
        self.assertEqual(entry['steps']['slack']['status'],'needs_attention')
        retried, = self.update({'action':'retry','id':entry['id'],'revision':entry['revision']},at=start)['entries']
        self.assertEqual(sum(action[0]=='slack' for action in self.provider.writes),1)
        self.assertEqual(retried['steps']['slack']['status'],'needs_attention')
        removed, = self.update({'action':'delete','id':retried['id'],'revision':retried['revision'],'confirmed':True},at=start)['entries']
        self.assertEqual(removed['steps']['slack']['status'],'needs_attention')
        self.assertEqual(sum(action[0]=='slack' for action in self.provider.writes),1)

    def test_sabbatical_import_pairs_dates_and_requires_verified_identity_for_deletion(self):
        primary={'id':'sabbatical-primary','etag':'primary-original','event_type':'outOfOffice','status':'confirmed',
                 'start':'2027-01-04T00:00:00-05:00','end':'2027-02-01T00:00:00-05:00','summary':'Sabbatical',
                 'display_url':'https://www.google.com/calendar/event?eid=synthetic'}
        shared={'id':'sabbatical-vacation','etag':'shared-original','status':'confirmed',
                'start_date':'2027-01-04','end_date':'2027-02-01','summary':'Sabbatical/Test Person/MM/Team Example'}
        self.provider.events[('primary',primary['id'])]=primary.copy()
        self.provider.events[(CONFIG['shared_calendar_id'],shared['id'])]=shared.copy()
        ooo.import_calendar(self.folder,CONFIG,[primary],[shared],observed=NOW)
        entry, = self.state()['entries']
        self.assertEqual(entry['end_date'],'2027-01-31')
        self.assertEqual(entry['source'],'imported')
        self.assertEqual(entry['steps']['shared']['status'],'imported')
        self.assertEqual(entry['steps']['primary']['link'],primary['display_url'])
        self.assertIsNone(ooo.link('https://www.google.com/redirect?url=synthetic'))
        self.assertEqual(entry['delete_hold_names'],['Sabbatical',shared['summary']])
        self.assertEqual(self.provider.writes,[])
        self.provider.events[('primary',primary['id'])]['etag']='changed'
        with self.assertRaisesRegex(ValueError,'changed'):
            self.act(entry,'delete')
        self.assertEqual(len(self.provider.events),2)
        self.provider.events[('primary',primary['id'])]['etag']=primary['etag']
        self.assertEqual(self.act(entry,'delete')['entries'],[])
        self.assertEqual({action[0] for action in self.provider.writes},{'delete'})
        self.assertEqual(self.provider.events,{})

    def test_timed_gmail_does_not_widen_and_missing_writers_stay_visible(self):
        self.provider.caps = dict.fromkeys(ooo.TARGETS,False)
        body = {**self.body,'all_day':False,'start_time':'13:30','end_time':'09:45'}
        entry, = self.update(body)['entries']
        self.assertEqual({x['status'] for x in entry['steps'].values()},{'blocked'})
        self.assertEqual(self.provider.writes,[])
        gmail = ooo.gmail_settings(entry)
        self.assertEqual(gmail['startTime'],ooo.milliseconds(ooo.clock('2027-01-04T13:30:00-05:00')))
        self.assertEqual(gmail['endTime'],ooo.milliseconds(ooo.clock('2027-01-31T09:45:00-05:00')))
        bad = {**body,'start_date':'2027-03-14','end_date':'2027-03-15','start_time':'02:30','idempotency_key':'nonexistent-local-time'}
        with self.assertRaisesRegex(ValueError,'daylight saving'):
            self.update(bad)


if __name__=='__main__':
    unittest.main()
