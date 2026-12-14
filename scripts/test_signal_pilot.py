"""Synthetic opt-in, projection and actual HTTP tests. No source accounts or shared data."""
from contextlib import closing, redirect_stdout
from datetime import timedelta
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'app'),str(ROOT),str(ROOT/'scripts')]
import signal_pilot as pilot
import private_review
import technical_win
import test_deal_dossiers as fixtures
import test_hex_reconciliation as credit
import test_team_patterns as patterns
from usage_reporting import save,read
import workbench


class Signals(unittest.TestCase):
    def fixture(self,kind):
        t=kind()
        t.setUp()
        self.addCleanup(t.doCleanups)
        return t

    def setUp(self):
        t=self.t=self.fixture(fixtures.DossierTest)
        t.update()
        common=dict(required_by_buyer=True,verified=True,at=t.stamp,source_url=fixtures.URL+'123')
        self.open=dict(**common,id='mapping',requirement='Split shipment',state='blocked',
                       next_test='Run a split order.',evidence='Buyer needs both warehouses.')
        self.done=dict(**common,id='sync',requirement='Historical sync',state='accepted',buyer_confirmed=True,
                       evidence='Buyer approved historical sync.',decision_by='buyer',acceptance_explicit=True,
                       decision_basis='recorded_buyer_decision')
        self.row=dict(checked_at=t.stamp,crm_modified_at=t.stamp,se_owner_id='10',deal_id='123',
                      coverage='verified',latest_context_checked=True,required_count=2,criteria=[self.done,self.open])
        self.packet=dict(owner_email=fixtures.OWNER,portal_id='32',role='ic',deals=[self.row])

    def get(self,page,t=None):
        t=t or self.t
        return pilot.view(t.root,t.profile['edition']['edition'],'mode=personal&view='+page,now=t.now)

    def mode(self,value,t=None,activity=False):
        t=t or self.t
        return pilot.update(t.root,t.profile['edition']['edition'],
                            dict(self.get('settings',t),mode=value,activity=activity),now=t.now)

    def test_default_silent_preview_and_disable(self):
        t=self.t
        self.assertEqual(self.get('settings')['mode'],'silent')
        self.assertFalse(self.get('settings')['activity'])
        self.assertFalse((t.folder/pilot.FILE).exists())
        local=lambda: private_review.view(t.root,'ic','work',now=t.now)['deals'][0]
        for n in (1,0):
            result=pilot.capture(t.root,{'technical':self.packet},now=t.now)
            self.assertEqual(result,{'technical':{'checked':1,'changed':n}})
        with self.assertRaises(ValueError):
            self.get('pipeline')
        self.assertNotIn('technical',local())
        self.mode('preview')
        item,=self.get('pipeline')['pipeline']
        self.assertEqual(local()['technical'],item)
        self.assertEqual((item['accepted'],item['total']),(1,2))
        self.assertEqual(item['criteria'][0]['next_test'],'Run a split order.')
        self.assertNotIn('Split shipment',json.dumps(private_review.view(t.root,'ic','profile',now=t.now)))
        self.mode('off')
        self.assertNotIn('technical',local())
        with self.assertRaises(ValueError):
            pilot.capture(t.root,{'technical':self.packet},now=t.now)

    def test_default_respects_daily_scope_for_both_roles(self):
        t=self.t
        for role in ('ic','manager'):
            t.profile['edition']['edition']=role
            for key,blocked in (('enabled',False),('recurring_requested',False),('state','proposed'),
                                ('authorization',{'owner':'someone@example.test'})):
                saved=t.profile['schedules'][key]
                for val,mode in ((blocked,'off'),(saved,'silent')):
                    t.profile['schedules'][key]=val
                    save(t.root/'workspace/profile.json',t.profile)
                    self.assertEqual(self.get('settings')['mode'],mode)
            t.profile['preferences']={'modules':{'daily_closeout':False}}
            save(t.root/'workspace/profile.json',t.profile)
            self.assertEqual(self.get('settings')['mode'],'off')
            del t.profile['preferences']

    def test_prior_demo_requires_explicit_preview_and_buyer_reaction(self):
        t=self.t
        def deal():
            return private_review.view(t.root,'ic','work',now=t.now)['deals'][0]
        self.mode('preview')
        self.assertNotIn('precedent',deal())
        t.now+=timedelta(minutes=1)
        t.update(wins=[dict(t.win,buyer_feedback_verified=True,buyer_response='liked',checked_at=t.now.isoformat())])
        self.assertEqual(deal()['precedent']['buyer_response'],'liked')
        for mode in ('silent','off'):
            self.mode(mode)
            self.assertNotIn('precedent',deal())

    def test_technical_requires_explicit_decision_and_independent_total(self):
        t=self.t
        self.mode('preview')
        for changes in (dict(buyer_confirmed=False),dict(decision_by='rep'),dict(acceptance_explicit=False),
                        dict(state='demonstrated'),dict(decision_basis='held_call'),
                        dict(at=(t.now+timedelta(seconds=1)).isoformat()),dict(source_url=fixtures.URL+'900'),
                        dict(source_url='https://app.gong.io/call?id=42'),dict(source_url='javascript:bad()')):
            row=dict(self.row,criteria=[self.open,dict(self.done,**changes)])
            with self.assertRaises(ValueError):
                technical_win.capture(t.root,t.profile,dict(self.packet,deals=[row]),now=t.now)
        for fields in (dict(required_count=1),dict(hasMore=True),dict(coverage='unknown'),dict(se_owner_id='11'),
                       dict(latest_context_checked=False),dict(criteria=[self.open,self.open])):
            with self.assertRaises(ValueError):
                technical_win.capture(t.root,t.profile,dict(self.packet,deals=[dict(self.row,**fields)]),now=t.now)
        self.assertEqual(self.get('pipeline')['pipeline'],[])

    def test_changed_revision_partial_revocation_and_corruption(self):
        t=self.t
        self.mode('preview')
        technical_win.capture(t.root,t.profile,self.packet,now=t.now)
        self.assertTrue(self.get('pipeline')['pipeline'])
        self.assertFalse(technical_win.summaries(t.root,t.profile,t.deals(),now=t.now+timedelta(hours=49)))
        self.assertFalse(technical_win.summaries(t.root,t.profile,[dict(t.deals()[0],
                        version=(t.now-timedelta(seconds=1)).isoformat())],now=t.now))
        t.profile['preferences']={'modules':{'daily_closeout':False}}
        save(t.root/'workspace/profile.json',t.profile)
        self.assertEqual(self.get('pipeline')['pipeline'],[])
        del t.profile['preferences']
        save(t.root/'workspace/profile.json',t.profile)
        now=t.now+timedelta(minutes=1)
        partial=dict(self.row,coverage='partial',checked_at=now.isoformat())
        technical_win.capture(t.root,t.profile,dict(self.packet,deals=[partial]),now=now)
        with self.assertRaises(ValueError):
            technical_win.capture(t.root,t.profile,self.packet,now=now)
        self.assertEqual(self.get('pipeline')['pipeline'],[])
        path=technical_win.store_path(t.folder,t.profile)
        state=read(path,{})
        state['deals']['123']=self.row
        save(path,state)
        self.assertEqual(self.get('pipeline')['pipeline'],[])

    def test_technical_routes_only_live_report(self):
        t=self.fixture(fixtures.DossierTest)
        t.profile.update(leadership={'source_reads_enabled':True})
        t.profile['edition']['edition']='manager'
        save(t.root/'workspace/profile.json',t.profile)
        roster=dict(manager_email=fixtures.OWNER,verified=True,observed_at=t.stamp,
                    source_url='https://app.slack.com/team/U00000001',
                    members=[dict(id=k,manager_email=fixtures.OWNER,relationship='direct_report',name=k.title(),
                                  work_email=k+'@example.test',slack_id='U1234567'+str(i),hubspot_owner_verified=True,
                                  hubspot_owner_id=str(i)) for i,k in enumerate(['one','two'],11)])
        path=t.root/'workspace/leadership/roster.json'
        save(path,roster)
        t.props['owner']='11'
        t.scan()
        t.update(role='manager',deals=[dict(t.deal,se_owner_id='11')])
        self.mode('preview',t)
        row=dict(self.row,se_owner_id='11',crm_modified_at=t.stamp,checked_at=t.stamp)
        packet=dict(self.packet,role='manager',deals=[row])
        technical_win.capture(t.root,t.profile,packet,now=t.now)
        self.assertTrue(self.get('pipeline&member=one',t)['pipeline'])
        self.assertFalse(self.get('pipeline&member=two',t)['pipeline'])
        roster['members'].pop(0)
        save(path,roster)
        with self.assertRaises(ValueError):
            self.get('pipeline&member=one',t)

    def test_no_settings_or_activity_inheritance(self):
        t=self.t
        t.profile['organization']={'timezone':'UTC'}
        save(t.root/'workspace/profile.json',t.profile)
        c=self.mode('silent',activity=True)
        packet=dict(binding=c['binding'],revision=c['revision'],seconds=17)
        t.now+=timedelta(seconds=20)
        self.assertTrue(pilot.update(t.root,'ic',packet,now=t.now)['recorded'])
        with self.assertRaises(ValueError):
            self.get('usage')
        self.mode('preview',activity=True)
        self.assertTrue(self.get('usage')['usage']['activity_enabled'])
        self.mode('silent')
        with self.assertRaises(ValueError):
            pilot.update(t.root,'ic',packet,now=t.now)
        self.mode('preview')
        self.assertFalse(self.get('usage')['usage']['activity_enabled'])
        t.profile['hubspot']['portal_id']='98'
        save(t.root/'workspace/profile.json',t.profile)
        self.assertEqual(self.get('settings')['mode'],'off')
        self.assertNotEqual(self.mode('silent')['binding'],c['binding'])
        with self.assertRaises(ValueError):
            pilot.update(t.root,'ic',c,now=t.now)
        t.profile['mode']='demo'
        save(t.root/'workspace/profile.json',t.profile)
        with self.assertRaises(ValueError):
            self.get('settings')

    def test_racing_opt_out(self):
        self.mode('preview')
        def race(*args,**kwargs):
            self.mode('off')
            return {'secret':'test'}
        with patch.object(pilot.usage_signals,'summary',race),self.assertRaises(ValueError):
            self.get('usage')

    def test_incomplete_lane_does_not_poison_others(self):
        t=self.fixture(credit.CreditTest)
        self.mode('preview',t)
        result=pilot.capture(t.root,dict(technical={},credit=t.packet),now=t.now)
        self.assertEqual(result['technical']['state'],'partial')
        self.assertEqual(result['credit']['flagged'],1)
        row,=self.get('credit',t)['credit']['items']
        self.assertEqual(row['deal_url'],credit.LINK)
        for page in ('patterns','coaching&member=test','credit&member=test','credit&view=usage','credit&mode=personal'):
            with self.assertRaises(ValueError):
                self.get(page,t)

    def test_team_individual_and_leadership_separation(self):
        t=self.fixture(patterns.Patterns)
        self.mode('silent',t)
        calls=[dict(deal_id=str(i),member='alex',source_url='https://app.gong.io/call?id='+str(i),
                    at=t.at,offset_seconds=i*10,speaker_verified=True,customer_call=True,
                    observation='Repeat mapping workshop '+str(i),attributed=True,
                    rework_verified=True,verified=True) for i in (1,3,5)]
        theme=dict(t.theme,id='repeat',member='alex',scope='individual',category='se',
                   kind='stop',examples=calls,title='Repeat mapping',action='Reuse discovery findings.')
        t.full['themes'].append(theme)
        packet=dict(t.packet,checked_at=t.at,**t.full)
        result=pilot.capture(t.root,dict(patterns=packet),now=t.now)
        self.assertTrue(result['patterns']['changed'])
        with self.assertRaises(ValueError):
            pilot.leadership(t.root,'month',now=t.now)
        with self.assertRaises(ValueError):
            self.get('patterns',t)
        self.mode('preview',t)
        self.assertEqual(pilot.leadership(t.root,'month',now=t.now)['groups'],[])
        data=self.get('patterns',t)['patterns']
        self.assertEqual(data['rollup']['accepted_then_lost'],1)
        self.assertEqual([r['scope'] for r in data['items']],['team'])
        self.assertNotIn('workshop',json.dumps(data))
        self.assertEqual(self.get('coaching&member=blair',t)['coaching']['items'],[])
        self.assertEqual(self.get('coaching&member=alex',t)['coaching']['items'][0]['kind'],'stop')
        data['items'][0]['member_count']=3
        with patch.object(pilot.team_patterns,'summary',return_value=data):
            self.assertEqual(pilot.leadership(t.root,'month',now=t.now)['groups'],
                             [{'category':'product','kind':'friction','themes':1}])

    def test_real_routes_reject_wrong_origin_role_and_revision(self):
        t=self.t
        server=ThreadingHTTPServer(('127.0.0.1',0),workbench.Handler)
        server.daemon_threads=False
        server.store=SimpleNamespace(mode='personal',root=t.root,folder=t.folder,lock=threading.RLock())
        thread=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def request(status,body=None,role='ic',**headers):
            conn=HTTPConnection('127.0.0.1',server.server_port,timeout=3)
            headers['X-Workbench-View']=role
            path='/api/signal-pilot?mode=personal'
            try:
                if body is not None:
                    headers.setdefault('Origin','http://127.0.0.1:'+str(server.server_port))
                    conn.request('POST',path,json.dumps(body),headers=headers)
                else:
                    conn.request('GET',path+'&view=settings',headers=headers)
                with conn.getresponse() as response:
                    self.assertEqual(response.status,status)
                    self.assertEqual(response.getheader('Cache-Control'),'no-store')
                    return json.loads(response.read())
            finally:
                conn.close()
        state=request(200)
        body=dict(state,mode='silent')
        request(403,role='manager')
        request(403,Host='outside.invalid')
        request(403,**{'Sec-Fetch-Site':'cross-site'})
        request(403,body,Origin='http://outside.invalid')
        request(409,dict(body,technical=self.packet))
        self.assertEqual(request(200,body)['mode'],'silent')
        request(409,body)
        server.shutdown()
        with closing(sqlite3.connect(t.folder/'backend-metrics.sqlite3')) as db:
            self.assertFalse(db.execute("select count(*) from traces where operation='POST signal-pilot'").fetchone()[0])
        self.assertNotIn(b'Split shipment',(t.folder/'backend-metrics.sqlite3').read_bytes())

    def test_cli_restricts_private_directory_and_output(self):
        t=self.t
        spec=importlib.util.spec_from_file_location('cli',Path(__file__).with_name('signal_pilot.py'))
        cli=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        cli.ROOT=t.root
        self.mode('silent')
        def invoke(path,code):
            out=io.StringIO()
            with patch.object(sys,'argv',['cli','capture',str(path)]),redirect_stdout(out):
                self.assertEqual(cli.main(),code)
            self.assertNotIn('shipment',out.getvalue())
            return json.loads(out.getvalue())
        path=t.folder/'delta.json'
        save(path,dict(technical=self.packet))
        self.assertEqual(invoke(path,0)['technical']['changed'],1)
        self.assertEqual(invoke(t.root/'workspace/profile.json',1)['state'],'partial')


if __name__=='__main__':
    unittest.main()
