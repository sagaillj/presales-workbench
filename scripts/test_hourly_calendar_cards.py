from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import sys
from pathlib import Path as _AppPath
sys.path.insert(0, str(_AppPath(__file__).resolve().parents[1] / 'app'))

import hourly_calendar_cards as cards
import task_freshness
from usage_reporting import read, save


class HourlyCalendarCardsTest(unittest.TestCase):
    now = datetime(2026, 12, 14, 15, tzinfo=timezone.utc)
    owner = 'owner@hubspot.com'
    guest = 'guest@hubspot.com'

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def event(self, ident, start, stop, **extras):
        return {'id': ident, 'start': (self.now+timedelta(hours=start)).isoformat(),
                'end': (self.now+timedelta(hours=stop)).isoformat(), 'status': 'confirmed', **extras}

    def test_ended_prep_leaves_active_list_and_preserves_history_and_followup(self):
        cards.remember(self.folder, [self.event('exact', -2, -1)], self.now)
        prep = {'id':'demo-task','calendar_task_kind':'demo_prep','calendar_event_id':'exact'}
        follow = {'id':'follow-up','calendar_task_kind':'follow_through','calendar_event_id':'exact'}
        unrelated = {'id':'missing-event','calendar_task_kind':'demo_prep','calendar_event_id':'other'}
        progress = {'tasks':{'saved':{'done':True,'updated_at':self.now.isoformat()}}}
        state = {'morning_plan':{'priorities':[prep,follow,unrelated], 'deal_work':[prep,follow,unrelated]},
                 'progress':progress}
        task_freshness.project(self.folder,state,self.now)
        self.assertEqual([r['id'] for r in state['morning_plan']['deal_work']], ['follow-up','missing-event'])
        self.assertEqual(state['morning_plan']['not_on_today'][0]['id'],'demo-task')
        self.assertTrue(state['progress']['tasks']['saved']['done'])

    def test_exact_reschedule_overlays_only_calendar_fields(self):
        old = self.event('meeting', -1, 0)
        old['at'] = old.pop('start')
        old['verified_at'] = (self.now-timedelta(minutes=1)).isoformat()
        old['prep_confirmation'] = 'written'
        save(self.folder/'calendar-prep-review.json',{'events':[old]})
        moved = self.event('meeting', 48, 49)
        class Connector:
            def call(self, method, params, timeout):
                self.params=params
                return moved
        connector = Connector()
        self.assertEqual(cards.reconcile_occurrences(self.folder,connector,'fixture',[],self.now,lambda r:r),1)
        self.assertEqual(connector.params['arguments'],{'calendar_id':'primary','event_id':'meeting'})
        merged = cards.merge_occurrences(self.folder,[old],self.now)[0]
        self.assertEqual(merged['at'],moved['start'])
        self.assertEqual(merged['verified_at'],old['verified_at'])
        self.assertEqual(merged['prep_confirmation'],'written')

    def test_known_decline_and_unknown_untimed_event(self):
        untimed = self.event('untimed',-2,-1,end_time_unspecified=True)
        cards.remember(self.folder,[untimed,{'id':'declined','status':'cancelled'}],self.now)
        saved = read(self.folder/cards.FILE,{})
        self.assertNotIn('untimed',saved)
        self.assertIn('canceled', cards.retirement_reason(
            {'calendar_event_id':'declined','calendar_task_kind':'one_on_one_prep'},saved,self.now))

    def test_explicit_task_can_verify_its_event_without_a_prep_registry(self):
        task = {'id': 'prep', 'calendar_event_id': 'invite', 'calendar_task_kind': 'meeting_prep',
                'due_at': (self.now-timedelta(days=3)).isoformat()}
        save(self.folder/'internal-work.json', {'items': [task, {**task, 'id': 'reply',
             'calendar_event_id': 'followup', 'calendar_task_kind': 'follow_through'}]})
        self.assertEqual(cards.nearby_occurrence_ids(self.folder,self.now), ['invite'])
        cards.remember(self.folder, [self.event('invite',-73,-72)], self.now)
        self.assertEqual(cards.nearby_occurrence_ids(self.folder,self.now), [])

    def test_only_open_unclaimed_bookings_share_one_freebusy_read(self):
        block = {'start': self.now.isoformat(), 'end': (self.now+timedelta(hours=1)).isoformat()}
        kept = {**block, 'title': 'Team sync'}
        moved = {**block, 'end': (self.now+timedelta(hours=2)).isoformat(), 'title': 'Old block'}
        save(self.folder/'internal-introductions.json', {'items':{
            'open': {'status':'open','email':self.guest,'outreach':{'body':'edited draft'},
                     'availability': {'organizer_events': [kept, moved]}},
            'queued': {'status':'open','email':'someone@hubspot.com'},
        }})
        save(self.folder/'do-for-me-batch.json',{'items':{'queued':{'status':'queued'}}})
        class Connector:
            calls = []
            def call(self, method, params, timeout):
                self.calls.append(params)
                return {'calendars':[{'calendar_id':'primary','busy':[block]}, {'calendar_id':'guest@hubspot.com','busy':[]}]}
        connector = Connector()
        result = cards.refresh_bookings(self.folder,connector,'fixture',self.owner,self.now,lambda r:r,calendar_verified=True)
        self.assertEqual(result,{'state':'checked','updated':1,'pending':0})
        row = read(self.folder/'internal-introductions.json',{})['items']
        self.assertEqual(row['open']['outreach']['body'],'edited draft')
        self.assertEqual(row['open']['availability']['organizer_events'],[kept])
        self.assertNotIn('availability',row['queued'])
        self.assertEqual(connector.calls[0]['arguments']['calendar_ids'],['primary',self.guest])
        self.assertEqual(cards.refresh_bookings(self.folder,connector,'fixture',self.owner,self.now,lambda r:r)['state'],'unchanged')
        self.assertEqual(len(connector.calls),1)

    def test_failed_freebusy_keeps_prior_availability(self):
        row = {'status':'open','email':self.guest,'availability':{'checked_at':(self.now-timedelta(hours=1)).isoformat()}}
        save(self.folder/'internal-introductions.json',{'items':{'open':row}})
        class Connector:
            def call(self, method, params, timeout):
                return {'calendars':[{'calendar_id':'primary','busy':[]},
                                     {'calendar_id':'guest@hubspot.com','busy':[],'errors':[{'reason':'forbidden'}]}]}
        result = cards.refresh_bookings(self.folder,Connector(),'fixture',self.owner,self.now,lambda r:r,calendar_verified=True)
        self.assertEqual(result,{'state':'partial','updated':0,'pending':1})
        self.assertEqual(read(self.folder/'internal-introductions.json',{})['items']['open'],row)

    def test_stale_calendar_cannot_retire_newer_prep(self):
        task={'calendar_event_id':'exact','type':'demo_build','verified_at':self.now.isoformat()}
        cards.remember(self.folder,[self.event('exact',-2,-1)],self.now-timedelta(minutes=1))
        observed=read(self.folder/cards.FILE,{})
        self.assertIsNone(cards.retirement_reason(task,observed,self.now))
        observed['exact']['revision']=2
        self.assertIsNone(cards.retirement_reason({**task,'verified_at':None,'calendar_revision':3},observed,self.now))

    def test_imported_state_rotates_failed_event_lookups(self):
        class Client:
            ids=[]
            def call(self,method,params,timeout):
                self.ids.append(params['arguments']['event_id'])
                raise TimeoutError()
        client=Client()
        save(self.folder/'state.json',{'tasks':[{'id':str(i),'event_id':str(i),'type':'demo_build'} for i in range(6)]})
        for hour in range(2):
            cards.reconcile_occurrences(self.folder,client,'fixture',[],self.now+timedelta(hours=hour),lambda r:r)
        self.assertEqual(len(set(client.ids)),6)

    def test_guest_rotation_and_pagination(self):
        class Client:
            batches=[]
            def call(self,method,params,timeout):
                args=params['arguments']
                if 'calendar_ids' in args:
                    self.batches.append(args['calendar_ids'][1:])
                    return {'calendars':[{'calendar_id':item,'busy':[]} for item in args['calendar_ids']]}
                if args.get('next_page_token')=='second':
                    return {'events':[{'id':'b'}]}
                return {'events':[{'id':'a'}],'next_page_token':'second'}
        client=Client()
        save(self.folder/'internal-introductions.json',{'items':{
            str(i):{'status':'open','email':f'guest{i}@hubspot.com'} for i in range(10)}})
        for hour in range(2):
            cards.refresh_bookings(self.folder,client,'fixture',self.owner,self.now+timedelta(hours=hour),
                                   lambda row:row,calendar_verified=True,zone='America/Denver')
        self.assertEqual(len(set(sum(client.batches,[]))),10)
        page=cards.search_events(client,'fixture',self.now,self.now+timedelta(hours=2),'UTC',lambda row:row)
        self.assertEqual([event['id'] for event in page['events']],['a','b'])

    def test_missing_audit_helper_disables_hourly_calls_before_connector(self):
        import hourly_calls
        result=hourly_calls.inventory(self.folder,None,'fixture',self.owner,self.now,lambda row:row)
        self.assertEqual(result['state'],'disabled')

    def test_snapshot_only_overlays_a_newer_verified_occurrence(self):
        old=(self.now-timedelta(hours=1)).isoformat()
        row={'id':'calendar:x','source_updated':old, 'at':old}
        active=self.event('x',1,2)
        cards.remember(self.folder,[active],self.now)
        observed=read(self.folder/cards.FILE,{})
        snapshot={'schedule':[row]}
        cards.project_schedule(snapshot,observed,self.now)
        self.assertEqual(snapshot['schedule'][0]['at'],active['start'])
        self.assertEqual(row['at'],old)
        observed['x']['status']='cancelled'
        cards.project_schedule(snapshot,observed,self.now)
        self.assertEqual(snapshot['schedule'],[])
