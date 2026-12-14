"""Synthetic personal workspaces only. No provider access, native jobs or live data."""
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT),str(ROOT/'app'),str(ROOT/'scripts')]
import one_on_one
import private_brief
import private_review
import qci_review
import workbench
from usage_reporting import read, save

NOW = datetime(2026,12,14,15,tzinfo=timezone.utc)
IC = 'ic@example.test'
MANAGER = 'manager@example.test'
OTHER = 'peer@example.test'
LINK = 'https://example.slack.com/archives/C001/p123456'


def profile(now=NOW, role='ic'):
    title = 'Solutions Engineer' if role=='ic' else 'Manager, Solutions Engineering'
    return dict(mode='personal',identity=dict(verified=True,email=IC,title=title),
                organization=dict(manager={'email':MANAGER,'verified_at':(now-timedelta(days=2)).isoformat()}),
                edition=dict(email=IC,edition=role,verified=True,observed_at=(now-timedelta(days=1)).isoformat(),
                             source_url='https://app.slack.com/team/U12345678'),
                schedules=dict(enabled=True,state='verified',recurring_requested=True,timezone='America/New_York',
                               authorization={'owner':IC,'state':'chat_authorization_recorded'}),
                read_requests={key:dict(requested=True,status='approved') for key in ('calendar','slack')})


def event(now=NOW, **changes):
    return {**dict(id='cal-primary',calendar_id='primary',summary='Confidential weekly 1:1',sequence=3,
                   status='confirmed',start=(now+timedelta(hours=1)).isoformat(),
                   end=(now+timedelta(minutes=90)).isoformat(),organizer={'email':MANAGER},
                   attendees=[{'email':v,'response_status':'accepted'} for v in (IC,MANAGER)]),**changes}


def topic(now=NOW, **changes):
    return {**dict(id='recurring',kind='rep_process',at=(now-timedelta(hours=2)).isoformat(),
                   topic='Provisioning',verified=True,status='open',source_url=LINK,
                   impact='Private friction delayed sandbox setup',ask='Can we pre-book the environment?'),**changes}


def packet(now=NOW, **changes):
    return {**dict(owner_email=IC,manager_email=MANAGER,checked_at=now.isoformat(),calendar_id='primary',
                   calendar_verified=True,events=[event(now)]),**changes}


def deal(number, **changes):
    return {**dict(deal_id=str(number),name='Fictional '+str(number),owner_email=IC,
                   source_url='https://app.hubspot.com/contacts/123/record/0-3/'+str(number),
                   changed_at=(NOW-timedelta(hours=number)).isoformat(),change='Evaluation extended',
                   blocker='',ask='Can we pair with an architect?',private_notes='Excluded detail'),**changes}


class PrivateBrief(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.folder=self.root/'workspace/personal'
        self.profile_path=self.folder.parent/'profile.json'
        self.profile=profile()
        save(self.profile_path,self.profile)

    def brief(self,deals=None,projects=None,now=NOW):
        return one_on_one.summary(self.root,self.profile,deals or [],projects or [],now=now)

    def ingest(self,**changes):
        return private_brief.ingest(self.root,packet(**changes),now=NOW)

    def test_calendar_identity_scope_and_receipt_age(self):
        for change in (dict(owner_email=OTHER),dict(calendar_verified=False),dict(calendar_id='shared'),
                       dict(checked_at=(NOW-timedelta(minutes=61)).isoformat()),dict(events=[event(calendar_id=OTHER)])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.ingest(**change)
        self.assertFalse((self.folder/one_on_one.FILE).exists())
        self.profile['schedules']['authorization']['owner']=OTHER
        save(self.profile_path,self.profile)
        with self.assertRaises(ValueError):
            self.ingest()

    def test_exact_two_person_meeting_and_cancellation(self):
        guests=event()['attendees']
        for bad in [event(attendeesOmitted=True),event(my_response_status='declined'),event(summary='Staff meeting'),
                    event(attendees=guests+[{'email':OTHER,'responseStatus':'accepted'}]),
                    event(organizer={'email':OTHER}),event(attendees=[guests[0],guests[0]]),
                    event(attendees=[guests[0],dict(guests[1],response_status='tentative')])]:
            self.ingest(events=[bad])
            self.assertEqual(self.brief([deal(1)]),{})
        self.ingest(events=[event(),event()])
        self.assertEqual(self.brief([deal(1)]),{})
        self.ingest()
        self.assertEqual(self.brief([deal(1)])['time'],'11:00 AM')
        self.assertEqual(self.brief(),{})
        self.assertFalse(self.brief([deal(1)],now=NOW+timedelta(hours=2)))
        self.ingest(events=[event(sequence=4,status='cancelled')])
        self.assertEqual(self.brief([deal(1)]),{})

    def test_date_markers_and_unidentified_attendees_do_not_qualify(self):
        guests=event()['attendees']
        for change in (dict(summary='Renewal review 1/1/2027'),dict(summary='Demo 1-1'),
                       dict(attendees=guests+[None]),dict(attendees=[dict(guests[0],additionalGuests=1),guests[1]]),
                       dict(attendees=[guests[0],dict(guests[1],additional_guests=1)])):
            self.assertFalse(one_on_one.exact_meeting(event(**change),IC,MANAGER))
        self.ingest(events=[event(summary=None,display_title='Weekly one-on-one')])
        self.assertTrue(self.brief([deal(1)]))

    def test_stale_delta_cannot_restore_cancelled_meeting(self):
        self.ingest()
        later=NOW+timedelta(minutes=10)
        unrelated=event(id='other-id',summary='Planning')
        cancelled=event(status='cancelled',sequence=4)
        self.assertEqual(one_on_one.observe(self.folder,IC,[cancelled,unrelated],later,'UTC'),0)
        stored=read(self.folder/one_on_one.FILE,{})['meetings']
        self.assertEqual(list(stored),['cal-primary'])
        self.assertNotIn('Confidential',str(stored))
        latest=later+timedelta(minutes=1)
        for at,row in [(NOW,event()),(latest,event()),(latest,event(sequence=None)),(latest,event(sequence=4))]:
            self.assertEqual(one_on_one.observe(self.folder,IC,[row],at,'UTC'),0)
            self.assertFalse(self.brief([deal(1)],now=latest))
        self.assertEqual(one_on_one.observe(self.folder,IC,[event(sequence=5)],latest,'UTC'),1)
        self.assertTrue(self.brief([deal(1)],now=latest))

    def test_only_recent_actionable_work_and_no_padding(self):
        self.ingest()
        unsuitable = [deal(8,owner_email=OTHER),deal(9,ask=''),deal(10,change=''),
                      deal(11,changed_at=(NOW-timedelta(days=8)).isoformat()),
                      deal(12,changed_at=(NOW+timedelta(seconds=1)).isoformat())]
        self.assertFalse(self.brief(unsuitable))
        result=self.brief(unsuitable+[deal(1)])
        self.assertEqual(len(result['deals']),1)
        self.assertNotIn('Excluded detail',json.dumps(result))
        many=self.brief([deal(i) for i in range(1,7)]+[deal(7,blocker='No test environment')])
        self.assertEqual([d['deal_id'] for d in many['deals']],['7','1','2','3','4'])
        project={'scope':'expanded','outcome':'Two teams reused the guide','date':NOW.date().isoformat()}
        projects=[project,dict(project,outcome=''),dict(project,scope='core'),dict(project,date='2026-11-01')]
        self.assertEqual(self.brief([],projects)['projects'],[project])

    def test_process_topics_require_corroboration_and_can_be_resolved(self):
        earlier=topic(id='earlier',at=(NOW-timedelta(days=2)).isoformat(),source_url=LINK+'#reply')
        self.ingest(observations=[topic(),earlier])
        self.assertFalse(self.brief())
        earlier['source_url']=LINK.replace('p123456','p789012')
        self.ingest(observations=[earlier])
        active=self.brief()['topics']
        self.assertEqual(len(active),1)
        self.assertEqual(len(active[0]['links']),2)
        self.ingest(observations=[topic(status='resolved',at=NOW.isoformat())])
        self.assertFalse(self.brief())
        self.ingest(observations=[topic()])
        self.assertFalse(self.brief())

    def test_process_trends_need_independent_threads_on_separate_local_days(self):
        root=LINK.replace('p123456','p1700000000000000')
        reply=LINK.replace('p123456','p1700000001000000')+'?thread_ts=1700000000.000000'
        earlier=topic(id='parent',at='2026-12-12T19:00:00Z',source_url=root)
        latest=topic(id='reply',at='2026-12-14T02:00:00Z',source_url=reply)
        same_day=topic(id='other',at='2026-12-13T23:30:00Z',source_url=LINK)
        self.ingest(observations=[latest,earlier,same_day])
        self.assertFalse(self.brief())
        corroboration=topic(id='independent',at='2026-12-12T20:00:00Z',source_url=LINK+'7')
        self.ingest(observations=[corroboration])
        self.assertEqual(self.brief()['topics'][0]['links'],[reply,LINK+'7'])

    def test_topic_authority_revocation_and_manager_reassignment(self):
        for bad in [topic(source_url='https://example.slack.com.invalid/thread'),
                    topic(source_url='https://example.slack.com@evil.test/fake'),
                    topic(source_url='https://mail.google.com/mail/thread'),
                    topic(source_url=LINK+'?access_token=unsuitable'),
                    topic(source_url=LINK+'?thread_ts=bad'),
                    topic(verified=False),topic(at=(NOW+timedelta(hours=1)).isoformat())]:
            with self.assertRaises(ValueError): self.ingest(observations=[bad])
        self.ingest(observations=[topic(kind='friction')])
        self.assertTrue(self.brief()['topics'])
        self.profile['read_requests']['slack']['requested']=False
        self.assertFalse(self.brief())
        self.profile=profile()
        self.profile['organization']['manager']['email']=OTHER
        self.assertFalse(self.brief([deal(1)]))
        self.profile=profile()
        self.profile['preferences']={'automatic_features':{'features':{'meeting_preparation':False}}}
        self.assertFalse(self.brief([deal(1)]))

    def test_role_dispatch_and_private_view_separation(self):
        self.ingest(observations=[topic(kind='friction')])
        overview=private_review.view(self.root,'ic','profile',now=NOW)
        self.assertIn('Private friction',json.dumps(overview['brief']))
        for page in ('work','quarter','previous-quarter','year','previous-year'):
            self.assertNotIn('Private friction',json.dumps(private_review.view(self.root,'ic',page,now=NOW)))
        self.assertIsNone(private_review.view(self.root,'manager','profile',now=NOW))
        save(self.profile_path,profile(role='manager'))
        self.assertIsNone(private_review.view(self.root,'ic','profile',now=NOW))
        manager=private_review.view(self.root,'manager','profile',now=NOW)
        self.assertEqual(set(manager),{'qci','binding'})
        self.assertNotEqual(overview['binding'],manager['binding'])
        with self.assertRaises(ValueError): self.ingest(observations=[topic(kind='project')])

    def test_real_cli_bounds_and_body_free_metrics(self):
        current=datetime.now(timezone.utc)
        save(self.profile_path,profile(current))
        script=self.root/'scripts/private_brief.py'
        script.parent.mkdir()
        shutil.copy2(ROOT/'scripts/private_brief.py',script)
        shutil.copytree(ROOT/'app',self.root/'app',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        def run(path,expected):
            result=subprocess.run([sys.executable,'-B',str(script),str(path)],cwd=self.root,
                                  capture_output=True,text=True,timeout=20)
            self.assertEqual(result.returncode,expected,result.stderr)
            self.assertNotIn('Private friction',result.stdout+result.stderr)
            return json.loads(result.stdout)
        receipt=packet(current,observations=[topic(current,kind='friction')])
        private=self.folder/'delta.json'
        save(private,receipt)
        self.assertEqual(run(private,0)['one_on_one'],1)
        self.assertNotIn('Confidential', (self.folder/one_on_one.FILE).read_text())
        outside=self.root/'delta.json'
        save(outside,receipt)
        self.assertEqual(run(outside,1)['state'],'partial')
        private.write_text(' '*1000001)
        self.assertEqual(run(private,1)['state'],'partial')
        db=sqlite3.connect(self.folder/'backend-metrics.sqlite3')
        try:
            rows=db.execute("SELECT operation,outcome FROM traces WHERE kind='cli'").fetchall()
            self.assertIn(('private-brief','completed'),rows)
            self.assertIn(('private-brief','failed'),rows)
            self.assertNotIn('Private friction',str(list(db.iterdump())))
        finally:
            db.close()

    def test_real_private_api_is_owner_only_and_no_store(self):
        current=datetime.now(timezone.utc)
        p=profile(current)
        save(self.profile_path,p)
        example=dict(kind='positive_feedback',source_url=LINK,at=current.isoformat(),
                     author='Reviewer',excerpt='Hidden source quote',relevance='Unique private recognition')
        qci_review.capture(self.root,p,{'owner_email':IC,'qci_evidence':[example]},now=current)
        server=ThreadingHTTPServer(('127.0.0.1',0),workbench.Handler)
        server.daemon_threads=False
        server.store=SimpleNamespace(mode='personal',root=self.root,folder=self.folder,lock=threading.RLock())
        thread=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True)
        thread.start()
        def get(expected,role='ic',query='mode=personal&view=year',**headers):
            conn=HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            try:
                if role: headers['X-Workbench-View']=role
                conn.request('GET','/api/private-review?'+query,headers=headers)
                with conn.getresponse() as response:
                    self.assertEqual(response.status,expected)
                    self.assertEqual(response.getheader('Cache-Control'),'no-store')
                    body=response.read().decode()
                    self.assertNotIn('Hidden source quote',body)
                    if expected==403:self.assertNotIn('Unique private recognition',body)
                    return json.loads(body)
            finally:
                conn.close()
        try:
            self.assertIn('Unique private recognition',get(200)['qci']['draft'])
            for query in ['mode=demo&view=year','view=year','mode=personal&view=invalid',
                          'mode=personal&view=year&view=profile','mode=personal&view=year&extra=1']:
                get(403,query=query)
            get(403,role=None)
            get(403,role='manager')
            get(403,Host='untrusted.example.test')
            get(403,**{'Sec-Fetch-Site':'cross-site'})
            save(self.profile_path,profile(current,'manager'))
            get(403)
            self.assertIn('Unique private recognition',get(200,role='manager')['qci']['draft'])
            server.store.mode='demo'
            get(403,role='manager')
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__=='__main__':
    unittest.main()
