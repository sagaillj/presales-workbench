"""Synthetic CRM activity discovery. No app server, credentials, or network."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import crm_delta as delta
import deal_assignment_fast as assignment
import local_checks
from usage_reporting import read, save
from leadership_pilot import Leadership

EMAIL='runner@example.test'
FRIDAY=datetime(2026,12,11,14,3,tzinfo=timezone.utc)
EMPTY={'total':0,'results':[]}


def row(key='91', at=FRIDAY-timedelta(minutes=5)):
    return {'id':key,'properties':{'hs_lastmodifieddate':at.isoformat(),'hs_timestamp':'2021-01-01T00:00:00Z'}}


class Activity(unittest.TestCase):
    def setUp(self):
        work=TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root=Path(work.name)
        self.folder=self.root/'workspace/personal'
        self.stamp=(datetime.now(timezone.utc)-timedelta(seconds=10)).isoformat()
        self.profile={'identity':{'verified':True,'email':EMAIL},
            'edition':{'email':EMAIL,'verified':True,'source_url':'https://app.slack.com/team/U0123456789',
                       'observed_at':self.stamp,'edition':'ic'},
            'hubspot':{'portal_id':'31','owner_id':'12','se_owner_property':'se','se_status_property':'status'},
            'read_requests':{'crm':{'requested':True},'calendar':{'requested':True}},
            'schedules':{'state':'verified','enabled':True,'timezone':'America/New_York',
                         'timezone_verified':True,'recurring_requested':True,
                         'light':{'enabled':True,'local_polling':True},
                         'jobs':[{'kind':'daily','readback':{'status':'ACTIVE'}}],
                         'authorization':{'owner':EMAIL,'local_polling':True,'state':'chat_authorization_recorded'}}}
        self.actor={'accountId':31,'userInformation':{'ownerId':12,'email':EMAIL}}
        self.requests=[]
        self.replies={}

    def ledger(self, at=FRIDAY, known=('22',)):
        save(self.folder/assignment.LEDGER,{'binding':assignment.binding_for(self.profile),
             'known':list(known),'checked_at':at.isoformat(),'membership_verified':True})

    @contextmanager
    def connect(self, _):
        yield self,'thread'

    def call(self, _, params, **kw):
        req=params['arguments']
        tool=params['tool']
        if tool=='hubspot.get_user_details':
            return {'structuredContent':self.actor}
        if tool=='hubspot.search_owners':
            return {'structuredContent':{'owners':[{'ownerId':56,'name':'Rep','isActive':True,'email':'rep@example.test'}]}}
        self.assertEqual(tool,'hubspot.search_crm_objects')
        self.requests.append(req)
        return {'structuredContent':self.replies.get(req['objectType'],EMPTY)}

    def poll(self, at=FRIDAY, approved=True):
        return delta.poll(self.root,self.folder,self.profile,at,lambda:approved,connect=self.connect)

    def test_optout_and_disabled_scope(self):
        self.assertEqual(self.poll(approved=False)['state'],'disabled')
        self.assertEqual(self.poll(FRIDAY+timedelta(days=1))['state'],'disabled')
        self.assertEqual(self.poll(FRIDAY-timedelta(hours=1))['state'],'disabled')
        self.ledger()
        self.profile['schedules']['light']['deal_intake_enabled']=False
        self.assertEqual(self.poll()['state'],'disabled')
        self.profile['preferences']={'modules':{'weekly_qci':False}}
        with patch('hourly_review.HourlyReview.start'):
            worker=local_checks.start_ic(self.root,self.folder,lambda:self.profile)
            self.assertEqual(worker.authorized_sources(),{'calendar'})
            self.assertFalse(worker.preference_source()['weekly_qci_reviews'])
            self.profile['identity']['verified']=False
            self.assertFalse(worker.preference_source()['enabled'])
            self.assertEqual(self.poll()['state'],'disabled')
        self.assertFalse(self.requests)

    def test_reject_stale_assignment_then_refresh_and_quiet_replay(self):
        self.ledger(FRIDAY-timedelta(hours=1))
        self.assertEqual(self.poll()['state'],'partial')
        self.ledger()
        self.assertEqual(self.poll()['attempts'],1)
        self.assertFalse(self.requests)
        retry=self.poll(FRIDAY+delta.RETRY)
        self.assertEqual((retry['state'],retry['attempts'],retry['model_turns']),('checked',2,0))
        self.assertEqual(len(self.requests),3)
        self.assertIsNone(self.poll(FRIDAY+2*delta.RETRY))
        self.assertEqual(len(self.requests),3)

    def test_account_mismatch_sealed_after_bounded_retry(self):
        self.ledger()
        self.actor['portalId']=33
        self.assertEqual(self.poll()['state'],'partial')
        self.actor['portalId']=31
        self.actor['userInformation']['ownerId']=13
        self.assertEqual(self.poll(FRIDAY+delta.RETRY)['state'],'partial')
        self.assertIsNone(self.poll(FRIDAY+2*delta.RETRY))
        self.assertFalse(self.requests)
        self.profile['hubspot']['owner_id']='13'
        self.ledger()
        self.assertEqual(self.poll(FRIDAY+3*delta.RETRY)['state'],'checked')

    def test_partial_resume_no_premature_complete_or_repeated_partitions(self):
        self.ledger()
        self.replies={'CALL':{'total':1,'results':[row()]},'NOTE':{**EMPTY,'hasMore':True}}
        partial=self.poll()
        self.assertEqual(partial['state'],'partial')
        self.assertEqual(len(partial['change_files']),1)
        self.assertEqual([g['kind'] for g in partial['gaps']],['NOTE'])
        self.replies.pop('NOTE')
        checked=self.poll(FRIDAY+delta.RETRY)
        self.assertEqual(checked['state'],'checked')
        self.assertEqual(checked['change_files'],partial['change_files'])
        self.assertEqual([r['objectType'] for r in self.requests],['CALL','MEETING','NOTE','NOTE'])
        self.assertEqual(self.requests[-1],self.requests[-2])

    def test_bad_pages_and_duplicate_inventory(self):
        for bad in ({**EMPTY,'offset':1},{**EMPTY,'hasMore':True},{'total':2,'results':[row(),row()]},
                    {'total':1,'results':[row(at=FRIDAY)]},{'total':2,'results':[row()],'offset':1}):
            _,complete=delta.page_changes(lambda *a:bad,'CALL',['22'],FRIDAY-timedelta(days=1),FRIDAY)
            self.assertFalse(complete,bad)
        with self.assertRaises(ValueError):
            delta.scan(self.folder,'ic',['22','22'],FRIDAY,None,lambda:True)
        pages=iter([{'total':2,'results':[row()],'offset':1},{'total':2,'results':[row('92')]}])
        found,complete=delta.page_changes(lambda *a:next(pages),'CALL',['22'],FRIDAY-timedelta(days=1),FRIDAY)
        self.assertTrue(complete)
        self.assertEqual(sorted(found),['91','92'])

    def test_exact_association_and_late_arrival(self):
        self.ledger(known=['22','23'])
        self.replies={'CALL':{'total':1,'results':[row()]},
                      'DEAL':{'total':1,'results':[{'id':'23','properties':{'hs_object_id':'23'}}]}}
        first=self.poll()
        self.assertEqual(first['state'],'checked')
        path=self.folder/'crm-activity'/first['scope']/'changes'
        stored=read(path/(first['change_files'][0]+'.json'),{})
        self.assertEqual(stored['changes']['91']['deal_ids'],['23'])
        self.assertTrue(stored['changes']['91']['occurred_at'].startswith('2021'))
        second=FRIDAY+timedelta(hours=1)
        self.ledger(at=second,known=['22','23'])
        self.replies['CALL']={'total':2,'results':[row(),row('92',FRIDAY-timedelta(minutes=8))]}
        self.requests.clear()
        late=self.poll(second)
        self.assertEqual(len(late['change_files']),1)
        self.assertEqual(list(read(path/(late['change_files'][0]+'.json'),{})['changes']),['92'])
        self.assertEqual(sum(req['objectType']=='DEAL' for req in self.requests),1)
        self.replies['DEAL']={'total':1,'results':[{'id':'30','properties':{'hs_object_id':'30'}}]}
        self.ledger(at=second+timedelta(hours=1),known=['22','23'])
        self.replies['CALL']={'total':1,'results':[row('93',second)]}
        self.assertEqual(self.poll(second+timedelta(hours=1))['state'],'partial')

    def test_partial_reverse_check_resumes_at_missing_associations(self):
        checks=[]
        def fetch(_,req):
            if req['objectType']=='CALL':
                return {'total':2,'results':[row(),row('92')]}
            if req['objectType']=='DEAL':
                checks.append(req['filterGroups'][0]['associatedWith'][0]['objectIds'][0])
                if len(checks)==2:
                    return {}
                return {'total':1,'results':[{'id':'22','properties':{'hs_object_id':'22'}}]}
            return EMPTY
        for expected in ('partial','checked'):
            result=delta.scan(self.folder,'ic',['22','23'],FRIDAY,fetch,lambda:True)
            self.assertEqual(result['state'],expected)
        self.assertEqual(checks,['91','92','92'])

    def test_revocation_between_page_and_commit_preserves_watermarks(self):
        granted=[True]
        def revoke(*args):
            granted[0]=False
            return {'total':1,'results':[row()]}
        with self.assertRaises(ValueError):
            delta.scan(self.folder,'ic',['22'],FRIDAY,revoke,lambda:granted[0])
        self.assertFalse(list(self.folder.rglob('*.json')))

    def test_pending_initial_window_retained_until_complete_and_wider_daily_check(self):
        bounds=[]
        def fetch(_,req):
            if req['objectType']=='CALL':
                bounds.append(req['filterGroups'][0]['filters'][0]['value'])
                if len(bounds)==1:
                    return {}
            return EMPTY
        for hours in (0,1,2,24):
            delta.scan(self.folder,'ic',['22'],FRIDAY+timedelta(hours=hours),fetch,lambda:True)
        self.assertEqual(bounds[0],bounds[1])
        self.assertGreater(int(bounds[2]),int(bounds[3]))

    def hints(self,now=FRIDAY):
        return delta.daily_changes(self.root,now.date(),now)

    def test_daily_partial_missing_current_grant_and_digest(self):
        save(self.folder.parent/'profile.json',self.profile)
        self.ledger()
        self.replies={'CALL':{'total':1,'results':[row()]},'MEETING':{}}
        slot=self.poll()
        hints=self.hints(FRIDAY+timedelta(hours=1))
        self.assertEqual(hints,{'state':'partial','ids':[('CALL','91','22')],'partial':['09:00'],
                                'missing':['10:00'],'truncated':False})
        self.assertNotIn('2021',str(hints))
        self.assertNotIn(EMAIL,str(hints))
        path=self.folder/'crm-activity'/slot['scope']/'changes'/(slot['change_files'][0]+'.json')
        body=read(path,{})
        save(path,{**body,'kind':'MEETING'})
        self.assertEqual(self.hints()['ids'],[])
        self.assertEqual(self.hints()['partial'],['09:00'])
        save(path,body)
        self.ledger(known=['29'])
        self.assertEqual(self.hints()['ids'],[])
        self.ledger()
        self.profile['read_requests']['crm']['requested']=False
        save(self.folder.parent/'profile.json',self.profile)
        self.assertEqual(self.hints()['state'],'unavailable')
        self.assertFalse(self.hints()['ids'])

    def test_daily_bounded_output_wrong_binding_and_corrupt_slot(self):
        save(self.folder.parent/'profile.json',self.profile)
        self.ledger()
        results=[row(str(n)) for n in range(1,76)]
        self.replies={kind:{'total':len(results),'results':results} for kind in delta.KINDS}
        self.poll()
        hints=self.hints()
        self.assertEqual(len(hints['ids']),100)
        self.assertTrue(hints['truncated'])
        self.assertEqual(hints['state'],'partial')
        path=self.folder/'crm-polls'/'2026-12-11'/'0900.json'
        slot=read(path,{})
        save(path,{**slot,'state':'partial'})
        self.assertEqual(self.hints()['ids'],[])
        self.assertEqual(self.hints()['partial'],['09:00'])
        save(path,slot)
        self.profile['hubspot']['owner_id']='14'
        self.ledger()
        save(self.folder.parent/'profile.json',self.profile)
        self.assertEqual(self.hints()['missing'],['09:00'])
        self.assertFalse(self.hints()['ids'])

    def test_manager_checked_inventory_only_no_weekly_seal(self):
        self.profile['edition']['edition']='manager'
        self.profile['leadership']={'source_reads_enabled':True}
        pilot=Leadership(self.root,allow_sample=False)
        save(self.folder.parent/'profile.json',self.profile)
        save(pilot.folder/'roster.json',{'manager_email':EMAIL,'verified':True,'observed_at':self.stamp,
             'source_url':self.profile['edition']['source_url'],'members':[{'name':'Rep','id':'one',
             'work_email':'rep@example.test','manager_email':EMAIL,'slack_id':'U12345678','relationship':'direct_report'}]})
        self.replies['DEAL']={'total':1,'results':[{'id':'500','properties':{'dealname':'Example','se':'56',
                                    'status':'Tracking','hs_is_closed':'false'}}]}
        self.replies['CALL']={'total':1,'results':[row()]}
        result=self.poll()
        self.assertEqual(result['state'],'checked',result)
        self.assertEqual(self.hints()['state'],'indexed')
        self.assertEqual(self.hints()['ids'],[('CALL','91','500')])
        self.profile['leadership']['source_reads_enabled']=False
        save(self.folder.parent/'profile.json',self.profile)
        self.assertFalse(self.hints()['ids'])
        for req in self.requests[1:]:
            self.assertEqual(req['filterGroups'][0]['associatedWith'][0]['objectIds'],['500'])
        self.assertEqual(len(self.requests),4)
        self.assertTrue((pilot.folder/'hourly-team-pipeline.json').is_file())
        self.assertFalse((pilot.folder/'contributor-profiles.json').exists())


if __name__=='__main__':
    unittest.main()
