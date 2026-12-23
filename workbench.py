#!/usr/bin/env python3
"""Portable, local-only Workbench. Python 3.10+; standard library only."""
import argparse
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import errno
import hashlib
import hmac
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import tempfile
import threading
from urllib.parse import urlsplit, parse_qs
import webbrowser
import zipfile

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'app'))
import local_changes, call_capture, automation_preferences, feature_execution
import live_activity, manual_review, outreach_groups, slack_draft, task_freshness, task_references
import delegation_queue, delegation_slack, delegation_inputs, workbench_intros
from delegation_dispatch import Dispatcher
from dfy_runner import Runner, verified_settings
import weekly_recap
import daily_recap
import onboarding
import orientation
import workbench_edition
import ooo, ooo_holidays, ooo_portable
from compensation import catalog_payload, preset_from_verified_profile
import product_feedback
import workbench_updates
import runtime_lock
import failure_reporting
import review_recovery_adapter
import operations
import review_audit
import deal_signals
import run_metrics
import review_evals
import usage_reporting
import backend_metrics
import pipeline_activity
import hubspot_won
import codex_usage
import career_opportunities
import demo_preparation
import adoption_reporting
from time_savings import savings_summary
from task_identity import catalog, project_completion, retire
from state_import import merge, validate_schedule
if (ROOT/'VERSION').exists():
    product_feedback.VERSION=(ROOT/'VERSION').read_text().strip()
from card_order import update_order
from task_archive import apply_archive, archive_state, project_archive, ArchiveConflict
ALLOWED_DIRS={'.agents','.claude','app','automations','desktop','docs','examples','scripts'}
ALLOWED_FILES={'workbench.py','README.md','START-HERE.html','START-HERE.txt','AGENTS.md','CLAUDE.md','profile.example.json','.gitignore','Start Workbench.command','Start Workbench.cmd','Start Leadership Pilot.command','VERSION','RELEASE-NOTES.md','BUNDLE-MANIFEST.json','PACKAGE-REPORT.json','SETUP-PROMPT.txt','USAGE-TERMS.md'}
STATE_KEYS={'demo_requests','demo_calendar','task_briefs','date','updated_at','queue','tasks','internal_work','calls','changes','notes','roster','sms_brief','communications','coaching','morning_plan','snapshot','metric_insights','workbench_calendar','weekly_suggestions','source_limits','prep_links','product_roadblocks','email_review','intake','task_history'}
def utcnow():return datetime.now(timezone.utc).isoformat()
def read_json(path,default=None):return json.loads(path.read_text()) if path.exists() else deepcopy(default)
def atomic_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',dir=path.parent,delete=False,encoding='utf-8') as f:
        json.dump(value,f,ensure_ascii=False,indent=2);f.write('\n');tmp=f.name
    os.replace(tmp,path)
def shift_demo(value,days):
    if isinstance(value,dict):return {k:shift_demo(v,days) for k,v in value.items()}
    if isinstance(value,list):return [shift_demo(v,days) for v in value]
    if isinstance(value,str):
        def change(m):
            try:return (date.fromisoformat(m[0])+timedelta(days=days)).isoformat()
            except ValueError:return m[0]
        return re.sub(r'\b\d{4}-\d{2}-\d{2}\b',change,value)
    return value
def validate_state(state):
    for k in ['tasks','calls','changes','notes','roster','internal_work']:
        if not isinstance(state.get(k),list):raise ValueError(k+' must be a list')
    plan=state.get('morning_plan',{})
    for k in ['priorities','internal','pending_updates','accomplishments','new_commitments','not_on_today']:
        if not isinstance(plan.get(k),list):raise ValueError('morning_plan.'+k+' must be a list')
    for x in state['tasks']:
        if not isinstance(x,dict) or not isinstance(x.get('id'),str) or not x['id']:raise ValueError('Each task needs a stable string id')
    for x in plan['priorities']:
        if not isinstance(x,dict) or not isinstance(x.get('task_id'),str):raise ValueError('Each priority needs task_id')
    validate_schedule(state.get('snapshot',{}).get('schedule',[]))
    return state

class Store:
    def __init__(self,root=ROOT,mode=None):
        self.root=Path(root);self.lock=threading.RLock()
        self.profile_path=self.root/'workspace/profile.json'
        self.profile=read_json(self.profile_path,read_json(self.root/'profile.example.json'))
        self.mode=mode or (self.profile.get('mode','personal') if self.profile_path.exists() else 'personal')
        if self.mode not in ['demo','personal']:raise ValueError('Mode must be demo or personal')
        self.folder=self.root/'workspace'/self.mode
        self.out_of_office=None
        identity=self.profile.get('identity',{})
        email=identity.get('email') if identity.get('verified') is True else None
        runner=(Runner(self.root,self.folder,delegation_queue,email,'scripts/do_for_me.py','automations/do-for-me.md')
                if self.mode=='personal' and email and verified_settings(self.root,self.folder,email) else None)
        self.dfy=Dispatcher(self.folder,delegation_queue,runner)
        self.state_path=self.folder/'state.json';self.progress_path=self.folder/'progress.json'
        with usage_reporting.edit_lock(self.folder,'.state-import.lock',wait=True):
            self._initialize_workspace()

    def _initialize_workspace(self):
        if not self.state_path.exists():
            name='demo-state.json' if self.mode=='demo' else 'empty-state.json'
            state=read_json(self.root/'examples'/name)
            if self.mode=='demo':
                state=shift_demo(state,(date.today()-date.fromisoformat(state['date'])).days)
                if isinstance(state.get('snapshot'),dict):
                    state['snapshot']['month']=date.today().strftime('%Y-%m')
                    if isinstance(state['snapshot'].get('metrics',{}).get('revenue'),dict):state['snapshot']['metrics']['revenue']['month']=state['snapshot']['month']
                # Demo counters should remain visible regardless of local hour.
                for row in state.get('product_roadblocks',{}).get('roadblocks',[]):row['submitted_at']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
            atomic_json(self.state_path,validate_state(state))
        if not self.progress_path.exists():atomic_json(self.progress_path,{'tasks':{},'updates':[],'revision':0})
        if self.mode=='personal':
            state=read_json(self.state_path);with_guides=orientation.ensure_orientation_tasks(deepcopy(state))
            if with_guides!=state:atomic_json(self.state_path,validate_state(with_guides))
    def manual_daily_review(self):
        profile=read_json(self.profile_path,self.profile)
        identity=profile.get('identity',{})
        email=identity.get('email') if identity.get('verified') is True else None
        disabled=profile.get('preferences',{}).get('modules',{}).get('daily_closeout') is False
        return manual_review.ManualReview(self.root,self.folder,email,'scripts/workbench_ops.py',
            'automations/daily-closeout.md',manual_review.daily_job_ids(profile),
            disabled_reason='Daily closeout is turned off in your Workbench preferences.' if disabled else '')

    def out_of_office_planner(self):
        if self.mode!='personal':return None
        settings=ooo_portable.settings(read_json(self.profile_path,self.profile),self.folder)
        if not settings:return None
        with self.lock:
            if self.out_of_office is None:
                self.out_of_office=ooo_portable.Planner(self.root,self.folder,settings)
            if self.out_of_office.settings!=settings:
                raise ValueError('Out-of-office connections changed. Restart Workbench to use the verified account settings.')
            return self.out_of_office

    def won_revenue(self, pilot=None, member=''):
        if self.mode!='personal':
            return {}
        def current():
            return hubspot_won.authority(read_json(self.profile_path,self.profile),pilot,member)
        return hubspot_won.project(self.root,self.folder,current(),current)

    def state(self):
        with self.lock:
            state=read_json(self.state_path);state['progress']=read_json(self.progress_path)
            state=project_archive(state,state['progress'])
            project_completion(state)
            state['card_order']=read_json(self.folder/'card-order.json',{'revision':0,'lanes':{}})
            profile=read_json(self.profile_path,self.profile)
            derived=preset_from_verified_profile(profile,catalog_payload(self.root/'workspace/compensation-role-catalog.json'))
            if derived:profile=deepcopy(profile);profile['compensation']=derived
            state['profile']=deepcopy(profile)
            state['deal_signals']=deal_signals.public(self.root) if self.mode=='personal' else None
            if self.mode=='personal' and isinstance(state.get('snapshot'),dict):
                state['snapshot']=self.workspace_schedule(state['snapshot'],profile)
                won=self.won_revenue()
                if won:
                    state['snapshot'].update(hubspot_won=won['months'],hubspot_won_state=won['state'],
                                             hubspot_won_current_month=won['current_month'])
            state['automation_features']=automation_preferences.state(profile)
            state['automation_features']['execution']=feature_execution.status(self.folder,state['automation_features'],profile)
            state['customization_journal']=local_changes.capture_status(self.root,force=False)
            state['time_savings']=savings_summary(state['progress'],zone=profile.get('organization',{}).get('timezone') or 'UTC',retrospective=read_json(self.folder/'time-savings-ledger.json',{}))
            state['workbench_calendar']=read_json(self.folder/'personal-calendar-days.json',state.get('workbench_calendar',{}))
            state['metric_insights']=read_json(self.folder/'metric-insights.json',state.get('metric_insights',{}))
            state['automation_costs']=read_json(self.folder/'automation-costs.json',{})
            state['value_assumptions']=profile.get('compensation',{})
            state['compensation_catalog']=catalog_payload(self.root/'workspace/compensation-role-catalog.json')
            state['workspace_mode']=self.mode
            state['automation_status']='UNKNOWN'
            state['orientation_status']=orientation.orientation_status(profile)
            state['schedule_status']=orientation.schedule_status(profile)
            state['schedule_note']=state['schedule_status']['note']
            state['review_recovery']=self.sync_review_recovery()
            task_freshness.project(self.folder,state)
            outreach_groups.project(state)
            state=demo_preparation.project_tasks(self.folder,state)
            if self.mode == 'personal':
                workbench_intros.project(self.folder,state)
                import deal_assignment_fast
                deal_assignment_fast.project(self.folder,state)
                import recommendation_checks
                recommendation_checks.project(state)
            references=task_references.assign(self.folder,state['morning_plan'])
            state['task_references']={key:references[key]['code'] for key in catalog(state) if key in references}
            if self.mode == 'personal':
                ledger = delegation_queue.entries(self.folder)
                batch = self.dfy_dashboard(state['progress'], ledger=ledger)
                returned = delegation_queue.returned_tasks(self.folder, state['progress'], batch)
                existing = catalog(state)
                state['tasks'].extend(card for card in returned if card['id'] not in existing)
                delegation_queue.hide_active(state['morning_plan'], batch, returned)
                state['delegation_queue'] = batch
                # A returned/cancelled build needs a fresh click, even when the
                # source evidence and agenda did not change between attempts.
                for task in state['morning_plan']['priorities']:
                    if task.get('demo_build'):
                        attempt = ledger['items'].get(task['task_id'], {})
                        task['demo_build']['build_attempt'] = attempt.get('queued_at', '')
            return state
    def workspace_schedule(self,snapshot,profile,*,reports=None):
        from calendar_snapshot import refresh_calendar
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        identity=profile.get('identity') or {}
        if identity.get('verified') is not True or not snapshot.get('schedule'):
            return snapshot
        owner=identity.get('email','').casefold()
        packet=read_json(self.folder/'shared-coaching-profile.json',{})
        manager=packet.get('owner_email') if packet.get('contributor_email')==owner else None
        organization=profile.get('organization') or {}
        manager=manager or (organization.get('manager') or {}).get('email')
        profiles={manager:'/?mode=personal#profile'} if isinstance(manager,str) else {}
        profiles.update(reports or {})
        try:zone=ZoneInfo(organization.get('timezone') or 'UTC')
        except (ValueError,ZoneInfoNotFoundError):zone=ZoneInfo('UTC')
        review=read_json(self.folder/'calendar-prep-review.json',{})
        return refresh_calendar(snapshot,review,owner=owner,profiles=profiles,
                                portal=(profile.get('hubspot') or {}).get('portal_id'),zone=zone,existing_only=True)
    def dfy_dashboard(self, progress, *, ledger=None):
        batch=delegation_queue.dashboard(self.folder,progress,ledger=ledger)
        return {**batch,'dispatch':self.dfy.status(batch['items'])}

    def delegate(self, body):
        with self.lock:
            ident, action = body.get('task_id'), body.get('action')
            if not isinstance(ident, str) or not 0 < len(ident) <= 250:
                raise ValueError('Choose an exact Workbench task.')
            if action == 'cancel':
                return delegation_queue.transition(self.folder, ident, 'cancel')
            if action != 'queue':
                raise ValueError('Choose a supported batch action.')
            state = self.state()
            lanes = state['morning_plan']
            task = next((row for lane in ('priorities', 'internal') for row in lanes[lane]
                         if (row.get('task_id') or row.get('id')) == ident and not row.get('waiting')), None)
            if not task or task.get('returned_snapshot') or task.get('delegation_issue', {}).get('return_pending'):
                existing = delegation_queue.entries(self.folder)['items'].get(ident, {})
                if existing.get('status') in {'queued', 'running'}:
                    return {'status': existing['status']}
                raise ValueError('Refresh the original task before queuing it.')
            progress = state['progress']['tasks'].get(ident, {})
            if any(progress.get(key) for key in ('done', 'archived', 'deleted', 'deleted_at')):
                raise ValueError('This task is no longer active.')
            if not task.get('demo_build') and (ident.startswith('demo-build:') or 'build_revision' in body or 'flow' in body):
                raise ValueError('Refresh the original demo before building it.')
            context, approval, _ = delegation_inputs.resolve(task, body)
            title = task.get('title') or task.get('label') or ident
            saved = {key: task[key] for key in ('title', 'why', 'short_action', 'recommendation', 'done_when',
                                                'link', 'source_url', 'deal_url', 'deal_id', 'task_ids') if key in task}
            prompt = 'Resolve this exact Workbench task using current source evidence and its permitted scope.'
            if task.get('demo_build'):
                identity = state.get('profile', {}).get('identity') or {}
                runner = self.dfy.runner
                if (self.mode != 'personal' or runner is None or identity.get('verified') is not True
                        or not identity.get('email') or identity['email'] != runner.email
                        or not verified_settings(self.root, self.folder, runner.email)):
                    raise ValueError('Connect the verified local runner to build this demo.')
                if body.get('build_attempt') != task['demo_build']['build_attempt']:
                    raise demo_preparation.Conflict('A previous build was returned. Refresh the demo before retrying.')
                build = demo_preparation.build_request(demo_preparation.snapshot(self.folder, state), body)
                prompt = build['prompt']
            elif approval and approval['type'] == 'calendar_invite':
                prompt = ('Recheck both calendars and use only the exact approved 30-minute slot. '
                          'Verify any existing invite or Slack send before attempting a write. '
                          'When a Slack draft is attached, verify the Slack send before inviting.')
            elif 'slack_text' in body:
                approval = delegation_slack.approval_for(state, task, body)
                prompt = 'Recheck the exact recipient and current need, then send only this approved Slack draft.'
            elif task.get('automation_feature_id') == 'demo_prep_booking':
                prompt = ('Follow docs/DEMO-PREP.md for this internal prep only. Recheck the demo, rep, '
                          'both calendars, existing bookings and prior intent. Require existing exact booking '
                          'authorization and event readback. Never invite customers, repeat an uncertain create '
                          'or change automatic booking preferences.')
            if not task.get('demo_build'):
                prompt += '\n' + json.dumps(saved, ensure_ascii=False)
            packet = {'task_id': ident, 'title': title, 'prompt': prompt,
                      'context': context, 'return_card': delegation_queue.return_card(task, 'internal' if task in lanes['internal'] else 'external')}
            if task.get('demo_build'):
                packet['build_guard'] = build['build_guard']
            if approval:
                packet['approval'] = approval
            return {'status': delegation_queue.enqueue(self.folder, packet, dispatch_now=True)}
    def project_demo_tasks(self,state,progress):
        state['progress']=progress
        state['profile']=read_json(self.profile_path,self.profile)
        if self.mode == 'personal':
            workbench_intros.project(self.folder,state)
            import deal_assignment_fast
            deal_assignment_fast.project(self.folder,state,include_inactive=True)
        return demo_preparation.project_tasks(self.folder,state)
    def sync_review_recovery(self):
        """Ingest only actual saved review receipts. Reads/polls never send or repair."""
        empty={'state':'not_recorded','external_write_performed':False,'source_coverage_complete':False,'review_complete':False}
        if self.mode!='personal':return empty
        pending=self.folder/'review-executions/pending';processed=self.folder/'review-executions/processed'
        status_path=self.folder/'review-recovery-sync.json'
        if any(path.is_symlink() for path in [pending.parent,pending,processed,status_path]):
            return {**empty,'state':'invalid_saved_receipt'}
        if not pending.exists() or not any(pending.glob('*.json')):return read_json(status_path,empty)
        lock=self.folder/'.review-recovery-ingestion.lock'
        try:descriptor=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        except FileExistsError:return {**empty,'state':'writer_contention'}
        try:
            os.write(descriptor,json.dumps({'pid':os.getpid(),'created_at':utcnow()}).encode());os.close(descriptor);result=read_json(status_path,empty)
            for path in sorted(pending.glob('*.json')):
                try:
                    if path.is_symlink():raise ValueError('Saved review receipt cannot be a symlink')
                    receipt=read_json(path)
                    if hashlib.sha256(json.dumps(receipt,sort_keys=True).encode()).hexdigest()!=path.stem:
                        raise ValueError('Saved review receipt changed')
                    result=review_recovery_adapter.sync_saved_review(self.folder,receipt['review'],receipt['run'],receipt.get('version','unknown'))
                    if result['state']=='ready':
                        processed.mkdir(parents=True,exist_ok=True);os.replace(path,processed/path.name)
                except (ValueError,TypeError,KeyError,OSError):result={**empty,'state':'invalid_saved_receipt'}
            remaining=len(list(pending.glob('*.json')))
            result={**result,'pending_saved_receipts':remaining}
            if remaining:result['state']='pending_saved_receipts'
            if read_json(status_path)!=result:atomic_json(status_path,result)
            return result
        finally:lock.unlink(missing_ok=True)
    def _queue_review_execution(self,receipt,validate_only=False):
        # This envelope is evidence only. Keep it outside task/view state and
        # never infer a real attempt from an import time, empty page or toggle.
        if (not isinstance(receipt,dict) or set(receipt)-{'schema_version','version','review','run'}
                or receipt.get('schema_version')!=1 or not isinstance(receipt.get('review'),dict)
                or not isinstance(receipt.get('run'),dict)):
            raise ValueError('Use the actual review_execution run/review receipt')
        version=receipt.get('version','unknown')
        if not isinstance(version,str) or not (version=='unknown' or re.fullmatch(r'\d{1,8}\.\d{1,8}\.\d{1,8}(?:-(?:alpha|beta|rc|dev)\.\d{1,8})?',version)):
            raise ValueError('Use the actual numeric release version or unknown')
        fingerprint=hashlib.sha256(json.dumps(receipt,sort_keys=True).encode()).hexdigest()
        pending=self.folder/'review-executions/pending'/f'{fingerprint}.json'
        processed=self.folder/'review-executions/processed'/pending.name
        if any(path.is_symlink() for path in [pending.parent.parent,pending.parent,processed.parent,pending,processed]):
            raise ValueError('Saved review receipts cannot use symlinks')
        if validate_only:return
        if not pending.exists() and not processed.exists():atomic_json(pending,receipt)
    @operations.instrument('onboarding', 'setup')
    def setup(self,body):
        with self.lock:
            profile=read_json(self.profile_path,read_json(self.root/'profile.example.json'))
            profile=onboarding.update(profile,body,catalog_payload(self.root/'workspace/compensation-role-catalog.json'))
            if body.get('action')=='demo_prep_preferences':profile=automation_preferences.update(profile,{'action':'set','changes':{'demo_prep_booking':body['enabled']},'revision':automation_preferences.state(profile)['revision']})
            atomic_json(self.profile_path,profile)
            local_changes.capture_status(self.root,True)
            if body.get('action')=='preferences' and ('feedback_cadence' in body or 'feedback_sharing' in body):
                folder=self.root/'workspace/personal';settings=read_json(folder/'product-feedback.json',{});pref=profile.get('preferences',{}).get('product_feedback',{})
                settings.update(enabled=pref.get('mode')!='off',cadence_weeks=pref.get('cadence_weeks',1),cadence_anchor=product_feedback.week_key(product_feedback.now_at(zone=profile.get('organization',{}).get('timezone') or 'UTC')))
                atomic_json(folder/'product-feedback.json',settings)
            summary=onboarding.handoff(profile)
            (self.root/'workspace/SETUP-HANDOFF.txt').write_text(summary+'\n')
            return {'saved':True,'profile':profile,'handoff':summary,'orientation_status':orientation.orientation_status(profile),'schedule_status':orientation.schedule_status(profile)}
    def import_one_on_one_actions(self,packet):
        if self.mode!='personal':
            raise ValueError('Use the verified assignee’s personal workspace.')
        from one_on_one_actions import import_rows
        with self.lock:
            profile=read_json(self.profile_path,self.profile)
            local=read_json(self.state_path)
            tasks=import_rows(packet,profile.get('identity',{}),catalog(local))
            if not tasks:return {'imported':True,'added':0,'progress_preserved':True}
            lanes={'priorities':[],'internal':[]}
            for task in tasks:
                lanes['priorities' if task['work_scope']=='customer' else 'internal'].append(task)
            return {**self.import_packet({'tasks':tasks,'morning_plan':lanes}), 'added':len(tasks)}

    @operations.instrument('onboarding', 'orientation')
    def record_orientation(self,receipt):
        if self.mode!='personal':raise ValueError('Record first-run work only in the personal workspace')
        with self.lock:
            profile=read_json(self.profile_path,read_json(self.root/'profile.example.json'))
            saved=orientation.record_orientation(profile,receipt,orientation.task_rows(read_json(self.state_path)),self.folder/'imports',utcnow())
            fingerprint=hashlib.sha256(json.dumps(receipt,sort_keys=True).encode()).hexdigest()
            atomic_json(self.folder/'orientation-receipts'/(fingerprint+'.json'),receipt)
            saved['onboarding']['first_run']['receipt_fingerprint']=fingerprint
            atomic_json(self.profile_path,saved)
            return {'recorded':True,'orientation_status':orientation.orientation_status(saved),'profile':saved,'receipt_fingerprint':fingerprint}
    def record_schedule(self,receipt):
        if self.mode!='personal':raise ValueError('Record native upkeep jobs only for the personal workspace')
        with self.lock:
            profile=read_json(self.profile_path,read_json(self.root/'profile.example.json'))
            saved=orientation.record_schedule(profile,receipt,utcnow())
            fingerprint=hashlib.sha256(json.dumps(receipt,sort_keys=True).encode()).hexdigest()
            atomic_json(self.folder/'schedule-receipts'/(fingerprint+'.json'),receipt)
            saved['schedules']['receipt_fingerprint']=fingerprint
            atomic_json(self.profile_path,saved)
            return {'recorded':True,'schedule_status':orientation.schedule_status(saved),'profile':saved,'receipt_fingerprint':fingerprint}
    def import_packet(self,packet):
        if not isinstance(packet,dict):raise ValueError('Import must be a JSON object')
        bad=set(packet)-STATE_KEYS-{'remove_task_ids','review_execution'}
        if bad:raise ValueError('Unsupported import keys: '+', '.join(sorted(bad)))
        if self.mode=='demo':raise ValueError('Use --mode personal to import source-backed work; demo data stays separate')
        remove=packet.get('remove_task_ids',[])
        if not isinstance(remove,list) or any(not isinstance(x,str) or not x.strip() or x.strip()!=x for x in remove):raise ValueError('remove_task_ids must be nonempty strings')
        fingerprint=hashlib.sha256(json.dumps(packet,sort_keys=True,allow_nan=False).encode()).hexdigest()
        with self.lock, usage_reporting.edit_lock(self.folder, '.state-import.lock', wait=True):
            if 'review_execution' in packet:self._queue_review_execution(packet['review_execution'],validate_only=True)
            state=read_json(self.state_path);incoming={k:v for k,v in packet.items() if k in STATE_KEYS}
            state=merge(state,incoming)
            if remove:retire(state,set(remove))
            state['updated_at']=utcnow();validate_state(state)
            atomic_json(self.state_path,state)
            atomic_json(self.folder/'imports'/f'{fingerprint}.json',packet)
            if 'review_execution' in packet:self._queue_review_execution(packet['review_execution'])
            return {'imported':True,'tasks':len(catalog(state)),'fingerprint':fingerprint,'progress_preserved':True,'review_recovery':self.sync_review_recovery()}
    def progress(self,body,*,receipt=False):
        if receipt and not ('task_id' in body or 'task_ids' in body):
            raise ValueError('Task receipts require a task update')
        spec=importlib.util.spec_from_file_location('task_progress',self.root/'app/task_progress.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with self.lock, usage_reporting.edit_lock(self.folder,'.progress-edit.lock',wait=True):
            state=read_json(self.state_path);progress=read_json(self.progress_path);now=utcnow()
            if body.get('delegation_run'):
                if self.mode != 'personal':
                    raise ValueError('Delegated completion requires the personal workspace.')
                row, result = delegation_queue.complete_claim(self.folder, {
                    'task_id': body.get('task_id'), 'run': body['delegation_run'],
                    'result': body.get('handoff_result')})
                ids = delegation_queue.original_tasks(row)
                tasks = catalog(self.project_demo_tasks(project_archive(state,progress),progress))
                for ident in ids:
                    tasks.setdefault(ident, {**row.get('return_card', {}), 'id': ident})
                module.apply_task_progress(progress, {'task_ids': ids, 'done': True}, set(tasks), now, tasks)
                for ident in ids:
                    if progress['tasks'][ident].get('updated_at') == now:
                        progress['tasks'][ident].update(provenance='verified_delegation', handoff_result=result)
            elif 'task_id' in body or 'task_ids' in body:
                ids=body.get('task_ids',[body.get('task_id')])
                tasks=catalog(self.project_demo_tasks(project_archive(state,progress),progress));module.apply_task_progress(progress,body,set(tasks),now,tasks)
            elif isinstance(body.get('note'),str) and 0<len(body['note'].strip())<=4000:
                progress['updates'].append({'id':os.urandom(8).hex(),'kind':body.get('kind','progress'),'context':body.get('context'),'text':body['note'].strip(),'at':now,'provenance':'user_reported_local_note'})
            else:raise ValueError('Invalid progress update')
            progress['revision']=progress.get('revision',0)+1;atomic_json(self.progress_path,progress)
            if receipt:
                saved=read_json(self.progress_path)
                return {'revision':saved['revision'],'tasks':{key:saved['tasks'][key] for key in ids}}
            return progress
    def archive(self,body):
        if not isinstance(body,dict) or set(body)!={'action','task_ids','revision'}:raise ValueError('Choose the exact archive action, items and revision')
        with self.lock, usage_reporting.edit_lock(self.folder,'.progress-edit.lock',wait=True):
            raw=read_json(self.state_path);progress=read_json(self.progress_path)
            state=self.project_demo_tasks(project_archive(raw,progress),progress);tasks=catalog(state)
            apply_archive(progress,body,tasks,state.get('task_briefs',{}).get('items',{}),utcnow(),state)
            if body['action']=='archive':
                for ident in body['task_ids']:
                    snapshot=progress['tasks'][ident]['archive_snapshot']
                    for field in ['priorities','internal']:
                        card=next((row for row in state.get('morning_plan',{}).get(field,[]) if ident in (row.get('task_ids') or [row.get('task_id') or row.get('id')])),None)
                        if card:snapshot.update(plan_card=deepcopy(card),plan_field=field);break
            progress['revision']=progress.get('revision',0)+1
            atomic_json(self.progress_path,progress)
            return archive_state(progress)
    def order(self,body):
        with self.lock, usage_reporting.edit_lock(self.folder,'.progress-edit.lock',wait=True):
            path=self.folder/'card-order.json';current=read_json(path,{'revision':0,'lanes':{}});state=read_json(self.state_path)
            progress=read_json(self.progress_path);state=self.project_demo_tasks(project_archive(state,progress),progress)
            task_freshness.project(self.folder,state);outreach_groups.project(state)
            result=update_order(current,body,state.get('morning_plan',{}),progress,utcnow());atomic_json(path,result);return result
    def suggestion(self,body):
        with self.lock, usage_reporting.edit_lock(self.folder,'.state-import.lock',wait=True):
            state=read_json(self.state_path);item=next((x for x in state.get('weekly_suggestions',{}).get('items',[]) if x['id']==body.get('id')),None)
            if not item or body.get('action') not in ['done','adopt']:raise ValueError('Unknown suggestion or action')
            if item.get('status')=='proposed':
                item.update(status='adopted' if body['action']=='adopt' else 'done',decided_at=utcnow())
                atomic_json(self.state_path,state)
                if body['action']=='adopt':
                    practices=read_json(self.folder/'adopted-practices.json',[])
                    if not any(x['id']==item['id'] for x in practices):practices.append(item);atomic_json(self.folder/'adopted-practices.json',practices)
            return state['weekly_suggestions']

def publish_launcher(server):
    # Rotate under the runtime lock. Keep the private key out of HTTP and exports.
    server.launch_key=secrets.token_hex(32)
    try:
        atomic_json(server.store.root/'workspace/.app-instance.json',server.launch_key)
    except OSError:
        server.launch_key=None
        print('Workbench is running, but automatic window reuse is unavailable.',file=sys.stderr)

def launcher_proof(key,challenge,root,port,mode):
    message=f'{challenge}:{port}:{mode}:{Path(root).resolve()}'.encode()
    return hmac.digest(key.encode(),message,'sha256').hex()

def same_server(root,port,mode):
    # Use loopback directly, without proxy or redirects. Read the marker after the
    # response so another launcher can finish startup while we wait on the socket.
    challenge=secrets.token_hex(16)
    conn=HTTPConnection('127.0.0.1',port,timeout=2)
    try:
        conn.request('GET','/api/edition',headers={'X-Workbench-Probe':challenge})
        with conn.getresponse() as response:
            if response.status!=200:return False
            body=json.loads(response.read(1024))
        key=read_json(root/'workspace/.app-instance.json')
        return (isinstance(key,str) and bool(re.fullmatch('[0-9a-f]{64}',key))
                and isinstance(body,dict) and body.get('launch_proof')==launcher_proof(key,challenge,root,port,mode))
    except (OSError,HTTPException,ValueError):
        return False
    finally:
        conn.close()

def update_response(store, installed, state):
    """The footer renders both manual Settings checks and background refreshes."""
    managed=(store.mode=='personal' and (store.root/'BUNDLE-MANIFEST.json').is_file()
             and not (store.root/'.git').exists())
    return {**state,'installed':installed,'managed_install':managed,
            'update_hold':workbench_updates.local_preview_hold(store.folder,store.root)}

class Handler(backend_metrics.HandlerMetrics,BaseHTTPRequestHandler):
    def metrics_folder(self):
        store=self.selected_store()
        return store.folder if store.mode=='personal' else None
    def log_message(self,*args):pass
    def send(self,status,value,mime='application/json; charset=utf-8'):
        body=value if isinstance(value,bytes) else json.dumps(value).encode()
        img_sources = "; img-src 'self' https://ca.slack-edge.com https://avatars.slack-edge.com" if urlsplit(self.path).path in {'/','/manager'} else ''
        self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'" + img_sources);self.end_headers();self.wfile.write(body)
    def selected_store(self):
        mode=parse_qs(urlsplit(self.path).query).get('mode',[self.server.store.mode])[0]
        if mode not in ['demo','personal']:raise ValueError('Invalid workspace mode')
        with self.server.store.lock:
            stores=getattr(self.server,'workspace_stores',{})
            if mode not in stores:stores[mode]=self.server.store if self.server.store.mode==mode else Store(self.server.store.root,mode)
            self.server.workspace_stores=stores
            return stores[mode]
    def pilot_reporting(self, store, config):
        reporting=usage_reporting.settings(store.folder,config)
        reporting['workspace_mode']=store.mode
        reporting['terms_text']=usage_reporting.effective_terms_text((store.root/'USAGE-TERMS.md').read_text(),reporting)
        reporting['maintainer_email']=read_json(store.root/'app/product-contact.json',{}).get('feedback_email')
        if store.mode=='personal' and usage_reporting.configured(config):
            reporting['named_reporting']=adoption_reporting.settings(store.folder,config)
        return reporting

    def accept_pilot_reporting(self, store, config, body):
        fields={'action','accepted','revision','disclosure','named_revision','named_disclosure','work_email'}
        current=self.pilot_reporting(store,config)
        named=current.get('named_reporting',{})
        if (set(body)!=fields or body['accepted'] is not True
                or body['disclosure']!=current['disclosure'] or body['named_disclosure']!=named.get('disclosure')
                or type(body['revision']) is not int or body['revision']!=current['revision']
                or type(body['named_revision']) is not int or body['named_revision']!=named.get('revision')
                or not current['configured'] or not named.get('configured')):
            raise ValueError('Reload the current pilot reporting disclosure before accepting.')
        address=adoption_reporting.email(body['work_email'])
        if named['accepted'] and named['work_email']!=address:
            raise ValueError('Changing an already reported identity requires maintainer reconciliation')
        # Each receipt is idempotent. If either save fails, reload its current revision and resume.
        if not current['accepted']:
            usage_reporting.accept(store.folder,{'action':'accept','accepted':True,
                                    'revision':body['revision'],'disclosure':current['disclosure']},config)
        if not named['accepted']:
            adoption_reporting.accept(store.folder,{'action':'accept','accepted':True,'work_email':address,
                                       'revision':body['named_revision'],'disclosure':named['disclosure']},config)
        return self.pilot_reporting(store,config)

    def edition(self):
        store=self.server.store
        profile=read_json(store.profile_path,store.profile)
        identity=profile.get('identity',{})
        return workbench_edition.public(profile.get('edition'),identity.get('email'))

    def redirect(self, target):
        self.send_response(302)
        self.send_header('Location',target)
        self.send_header('Content-Length','0')
        self.send_header('Cache-Control','no-store')
        self.end_headers()

    def do_GET(self):
        request=urlsplit(self.path)
        route=request.path
        query=parse_qs(request.query)
        port=self.server.server_address[1]
        if route in {'/api/out-of-office','/api/out-of-office/holidays'}:
            if self.headers.get('Host') not in {f'127.0.0.1:{port}',f'localhost:{port}'}:
                return self.send(403,{'error':'Local host required'})
            try:
                planner=self.selected_store().out_of_office_planner()
                if not planner:return self.send(403,{'error':'Finish verifying your personal Workbench account to use out of office.'})
                if route.endswith('/holidays'):
                    return self.send(200,ooo_holidays.snapshot(planner.settings,planner.connection,query.get('month',[''])[0]))
                return self.send(200,planner.state())
            except ValueError as error:return self.send(400,{'error':str(error)})
            except OSError:return self.send(503,{'error':'Out-of-office settings are unavailable.'})
        if (route in {'/manager','/api/edition','/api/my-profile','/api/private-review','/api/signal-pilot','/api/weekly-review'} or route.startswith('/api/leadership')) and self.headers.get('Host') not in {f'127.0.0.1:{port}',f'localhost:{port}'}:
            return self.send(403,{'error':'Local host required'})
        if route=='/api/leadership/insights-sheet':
            import manager_insights_sheet
            store=self.server.store
            if (store.mode!='personal' or query!={'mode':['personal']}
                    or self.headers.get('Sec-Fetch-Site','same-origin')!='same-origin'):
                return self.send(403,{'error':'Verified personal manager view required'})
            try:
                return self.send(200,manager_insights_sheet.view(store.root))
            except manager_insights_sheet.SAFE_ERRORS:
                return self.send(403,{'error':'Verified personal manager view required'})
        if route=='/api/weekly-review':
            import weekly_review
            store=self.server.store
            params=parse_qs(request.query,keep_blank_values=True)
            if (store.mode!='personal' or set(params)!={'mode','view'} or params['mode']!=['personal']
                    or len(params['view'])!=1 or self.headers.get('Sec-Fetch-Site','same-origin')!='same-origin'):
                return self.send(403,{'error':'Local owner view required'})
            try:
                result=weekly_review.view(store.root,self.headers.get('X-Workbench-View'),params['view'][0])
            except weekly_review.ERRORS:
                return self.send(403,{'error':'Verified personal view required'})
            return self.send(200,result)
        if route=='/api/signal-pilot':
            import signal_pilot
            store=self.server.store
            try:
                signal_pilot.require(store.mode=='personal' and self.headers.get('Sec-Fetch-Site','same-origin')=='same-origin')
                result=signal_pilot.view(store.root,self.headers.get('X-Workbench-View'),request.query)
            except signal_pilot.ERRORS:
                return self.send(403,{'error':'Verified personal view required'})
            return self.send(200,result)
        if route=='/api/private-review':
            import private_review
            store=self.server.store
            params=parse_qs(request.query,keep_blank_values=True)
            if (store.mode!='personal' or set(params)!={'mode','view'} or params['mode']!=['personal']
                    or len(params['view'])!=1 or self.headers.get('Sec-Fetch-Site','same-origin')!='same-origin'):
                return self.send(403,{'error':'Local owner view required'})
            try:
                output=private_review.view(store.root,self.headers.get('X-Workbench-View'),params['view'][0])
            except (ValueError,TypeError,AttributeError,OSError):
                output=None
            if output is None:return self.send(403,{'error':'Verified owner required'})
            return self.send(200,output)
        if route=='/api/my-profile':
            from contributor_profile import own_profile_metrics, own_shared_profile
            from deal_signals import own_pipeline
            store=self.selected_store()
            if store.mode!='personal':
                return self.send(200,None)
            profile=read_json(store.profile_path,store.profile)
            result=own_shared_profile(store.folder,profile.get('identity') or {})
            if result and not result.get('manager'):
                result['manager']=(profile.get('organization',{}).get('manager') or {}).get('name')
            if result:
                snapshot=read_json(store.state_path,{}).get('snapshot') or {}
                result['metrics']=own_profile_metrics(snapshot)
                result['metrics']['hubspot_won']=store.won_revenue()
                result['pipeline']=pipeline_activity.enrich(own_pipeline(store.root),store.folder,pipeline_activity.authorize(profile,None,''))
            return self.send(200,result)
        if route=='/api/edition':
            edition=self.edition() if self.selected_store().mode=='personal' else workbench_edition.public({})
            challenge=self.headers.get('X-Workbench-Probe','')
            key=getattr(self.server,'launch_key',None)
            if key and re.fullmatch('[0-9a-f]{32}',challenge):
                store=self.server.store
                edition['launch_proof']=launcher_proof(key,challenge,store.root,port,store.mode)
            return self.send(200,edition)
        manager_settings=(route=='/' and self.selected_store().mode=='personal' and
                          self.edition()['edition']=='manager' and query.get('settings')==['1'])
        if route=='/' and self.selected_store().mode=='personal' and self.edition()['edition']=='manager' and not manager_settings:
            return self.redirect('/manager?mode=personal')
        if route=='/manager' or route.startswith('/api/leadership') or route.startswith('/leadership'):
            if self.selected_store().mode!='personal' or self.edition()['edition']!='manager':
                return self.send(404,{'error':'Verified Manager Edition required'})
            from leadership_pilot import Leadership, LEADERSHIP_ASSETS, leadership_asset
            root=self.server.store.root
            pilot=Leadership(root,allow_sample=False)
            if route in {'/manager',*LEADERSHIP_ASSETS}:
                body,kind=leadership_asset(route,workbench=root/'app')
                if route=='/manager':body=body.replace(b'</head>',b'<link rel="stylesheet" href="/ooo.css"><script defer src="/ooo.js"></script></head>',1)
                return self.send(200,body,kind)
            if route=='/api/leadership':
                state=pilot.state()
                if not state.get('profile'):
                    from contributor_profile import workspace_identity
                    store=self.selected_store()
                    identity=read_json(store.profile_path,store.profile).get('identity') or {}
                    state['profile']={'name':identity.get('display_name') or identity.get('name'),
                                      **workspace_identity(store.folder,identity)}
                state['deal_signals']=deal_signals.public(root) if state['mode']=='verified' else None
                state['team_calendar_enabled']=state['mode']=='verified'
                state['commitment_actions_enabled']=state['mode']=='verified'
                return self.send(200,state)
            if route=='/api/leadership/day':
                from urllib.parse import urlencode
                store=self.selected_store()
                profile=read_json(store.profile_path,store.profile)
                scope=pilot.scope() or {}
                reports={member['work_email']:'/manager?'+urlencode({'mode':'personal','person':member['id'],'section':'shared'})
                         for member in scope.get('members',[]) if member.get('work_email')}
                snapshot=read_json(store.state_path,{}).get('snapshot') or {}
                schedule=store.workspace_schedule(snapshot,profile,reports=reports)
                return self.send(200,{'events':schedule.get('schedule',[]),
                                      'timezone':profile.get('organization',{}).get('timezone') or 'UTC'})
            if route=='/api/leadership/prep':return self.send(200,pilot.continuity())
            if route=='/api/leadership/review':return self.send(200,pilot.review())
            if route=='/api/leadership/contributor':
                selected=query.get('person',[])
                profile=pilot.contributor(selected[0]) if len(selected)==1 else None
                if profile and self.selected_store().mode=='personal':
                    store=self.selected_store()
                    operator=read_json(store.profile_path,store.profile)
                    access=pipeline_activity.authorize(operator,pilot,selected[0])
                    profile['pipeline']=pipeline_activity.enrich(profile['pipeline'],store.folder,access,selected[0])
                    profile['metrics']['hubspot_won']=store.won_revenue(pilot,selected[0])
                return self.send(200,profile) if profile else self.send(404,{'error':'Direct report unavailable'})
            if route=='/api/leadership/daily-recap':
                store=self.selected_store()
                profile=read_json(store.profile_path,store.profile)
                zone=profile.get('organization',{}).get('timezone') or 'UTC'
                if query.get('history')==['1']:
                    scope=pilot.scope()
                    runs=daily_recap.execution_history(store.folder,zone,manager_folder=pilot.folder/'daily-reviews',
                                                       owner=scope['email'] if scope and not pilot.preview_roster else None)
                    return self.send(200,{'runs':runs})
                manager_recap=pilot.recap()
                personal_recap=daily_recap.latest_execution(store.folder,zone)
                recap=max(filter(None,(manager_recap,personal_recap)),key=lambda row:row['date'],default=None)
                return self.send(200,recap)
            if route=='/api/leadership/coaching':
                selected=query.get('person',[])
                notes=pilot.coaching(selected[0]) if len(selected)==1 else None
                if notes is not None:return self.send(200,{'notes':notes,'one_on_one':pilot.one_on_one(selected[0])})
                return self.send(404,{'error':'Person unavailable'})
            if route=='/api/leadership/team-calendar':
                selected=query.get('week',[None])
                try:week=pilot.team_calendar(selected[0]) if len(selected)==1 else None
                except (ValueError,KeyError):week=None
                return self.send(200,week) if week else self.send(404,{'error':'Team calendar unavailable'})
            return self.send(404,{'error':'Not found'})
        if route in ['/setup','/setup/']:
            # Older bookmarks still enter the app. Setup is handled by the assistant.
            try:mode=self.selected_store().mode
            except ValueError as e:return self.send(400,{'error':str(e)})
            self.send_response(302);self.send_header('Location','/?mode='+mode);self.send_header('Content-Length','0');self.send_header('Cache-Control','no-store');self.end_headers();return
        if route=='/usage-terms':
            store=self.selected_store();text=(store.root/'USAGE-TERMS.md').read_text();state=usage_reporting.settings(store.folder,read_json(store.root/'app/usage-collector.json',{}));return self.send(200,usage_reporting.effective_terms_text(text,state).encode(),'text/plain; charset=utf-8')
        if route=='/api/usage-reporting':
            store=self.selected_store()
            config=read_json(store.root/'app/usage-collector.json',{})
            return self.send(200,self.pilot_reporting(store,config))
        if route=='/api/adoption-reporting':
            store=self.selected_store();return self.send(200,adoption_reporting.settings(store.folder,read_json(store.root/'app/usage-collector.json',{})))
        if route.startswith('/profile-logo/'):
            from leadership_pilot import Leadership
            import profile_visuals
            store=self.selected_store()
            match=re.fullmatch(r'/profile-logo/([1-9][0-9]{0,19})/(company|partner)/([a-f0-9]{64})\.png',route)
            selected=query.get('member',[''])
            if (match and store.mode=='personal' and len(selected)==1 and
                    self.headers.get('Host') in {f'127.0.0.1:{port}',f'localhost:{port}'}):
                member=selected[0]
                pilot=Leadership(store.root,allow_sample=False) if member else None
                access=pipeline_activity.authorize(read_json(store.profile_path,{}),pilot,member)
                if access:
                    ident,kind,digest=match.groups()
                    data=profile_visuals.image(store.folder,ident,kind,digest)
                    if data:
                        pipeline=(pilot.contributor(member) or {}).get('pipeline',{}) if member else deal_signals.own_pipeline(store.root)
                        deal=next((row for row in pipeline.get('deals',[]) if row['id']==ident),None)
                        if deal:
                            logos=profile_visuals.logos(store.folder,access,deal)
                            url=(logos if kind=='company' else logos.get('partner',{})).get('logo_url','')
                            if url.partition('?')[0]==route:return self.send(200,data,'image/png')
            return self.send(404,{'error':'Logo unavailable'})
        if route.startswith('/deal-logo/') and route.endswith('.png'):
            asset=demo_preparation.deal_logo_asset(self.selected_store().folder,route.removeprefix('/deal-logo/').removesuffix('.png'))
            if asset:return self.send(200,asset.read_bytes(),'image/png')
            return self.send(404,{'error':'Company logo unavailable'})
        if route=='/api/do-for-me':
            store=self.selected_store()
            if store.mode!='personal':return self.send(404,{'error':'Personal Workbench required'})
            return self.send(200,store.dfy_dashboard(read_json(store.progress_path)))
        if route.startswith('/intro-calendar-crop/'):
            store=self.selected_store()
            asset=workbench_intros.crop_asset(store.folder,route.removeprefix('/intro-calendar-crop/'))
            if asset:return self.send(200,asset.read_bytes(),'image/jpeg')
            return self.send(404,{'error':'Calendar image unavailable'})
        if route=='/api/workbench-recap':
            return self.send(200,weekly_recap.latest(self.selected_store().folder))
        if route=='/api/daily-recap':
            store=self.selected_store()
            if query.get('history')==['1'] and self.headers.get('Host') not in {f'127.0.0.1:{port}',f'localhost:{port}'}:
                return self.send(403,{'error':'Local host required'})
            if query.get('history')==['1'] and store.mode!='personal':return self.send(200,{'runs':[]})
            if store.mode!='personal':return self.send(200,None)
            profile=read_json(store.profile_path,store.profile)
            zone=profile.get('organization',{}).get('timezone') or 'UTC'
            if query.get('history')==['1']:return self.send(200,{'runs':daily_recap.execution_history(store.folder,zone)})
            return self.send(200,daily_recap.latest_execution(store.folder,zone))
        if route.startswith('/workbench-recap/'):
            asset=weekly_recap.image_asset(self.selected_store().folder,route.removeprefix('/workbench-recap/'))
            if asset:return self.send(200,asset.read_bytes(),'image/webp' if asset.suffix=='.webp' else 'image/png')
            return self.send(404,{'error':'Recap image unavailable'})
        if route in {'/api/live-activity','/api/manual-review','/api/run-metrics','/api/review-health'}:
            store=self.selected_store()
            port=self.server.server_address[1]
            if self.headers.get('Host') not in {f'127.0.0.1:{port}',f'localhost:{port}'}:
                return self.send(403,{'error':'Local host required'})
            if route=='/api/run-metrics':
                return self.send(200,run_metrics.dashboard(store.folder) if store.mode=='personal' else {})
            if route=='/api/review-health':
                return self.send(200,review_audit.health(store.folder) if store.mode=='personal' else {})
            if route=='/api/manual-review' and store.mode!='personal':
                return self.send(404,{'error':'Personal Workbench required'})
            activity=live_activity.status(store.folder) if route=='/api/live-activity' else None
            if store.mode!='personal':return self.send(200,activity)
            if activity is not None and not activity['active'] and store.out_of_office:
                activity=ooo.browser_activity(store.out_of_office.folder) or activity
            try:status=store.manual_daily_review().status()
            except (OSError,ValueError,TypeError,sqlite3.Error):
                status={'state':'unavailable','available':False,'active':False,'message':'Could not check daily review status.'}
            return self.send(200,status if activity is None else manual_review.live_status(activity,status))
        if route=='/api/codex-usage':return self.send(200,codex_usage.summary(self.selected_store().folder,week=parse_qs(urlsplit(self.path).query).get('week',[None])[0],zone=read_json(self.server.store.profile_path,self.server.store.profile).get('organization',{}).get('timezone') or 'UTC'))
        if route=='/api/demo-preparation':
            try:
                store=self.selected_store();packet=demo_preparation.snapshot(store.folder,store.state())
                ids=parse_qs(urlsplit(self.path).query).get('id',[])
                if ids:
                    if len(ids)!=1:raise ValueError('Use one demo prep ID')
                    return self.send(200,demo_preparation.current_card(packet,ids[0]))
                return self.send(200,packet)
            except LookupError as e:return self.send(404,{'error':str(e)})
            except (OSError,ValueError,TypeError):return self.send(503,{'error':'Demo preparation unavailable. Saved work is preserved.'})
        if route=='/api/career-opportunities':return self.send(200,career_opportunities.summary(self.selected_store().folder))
        if route=='/api/operations':
            store=self.selected_store()
            try:
                store.sync_review_recovery()
                return self.send(200,{'health':operations.health(store.folder),'evals':review_evals.status(store.folder),'maintainer':False,'backend':backend_metrics.summary(store.folder),'onboarding':orientation.orientation_status(read_json(store.profile_path,store.profile))})
            except (OSError,ValueError,__import__('sqlite3').Error):return self.send(503,{'error':'Operations history is unavailable; work and progress are preserved.'})
        if route=='/api/operations/report':
            store=self.selected_store()
            if store.mode!='personal':return self.send(400,{'error':'Sample data cannot be shared as usage'})
            profile=read_json(store.profile_path,store.profile)
            report=operations.usage_report(store.folder,read_json(store.progress_path,{}),(store.root/'VERSION').read_text().strip(),profile.get('organization',{}).get('timezone') or 'UTC')
            return self.send(200,report)
        if route=='/api/workbench-update':
            store=self.selected_store()
            installed=(ROOT/'VERSION').read_text().strip()
            if store.mode!='personal':return self.send(200,{'installed':installed,'available':False})
            state=workbench_updates.state(store.folder,installed=installed,root=ROOT)
            return self.send(200,update_response(store,installed,state))
        if route=='/api/review-failure-reporting':
            store=self.selected_store();sync=store.sync_review_recovery();result=failure_reporting.settings(store.folder,read_json(store.root/'app/review-recovery-config.json',{}));result['recovery_ingestion_state']=sync['state'];result['maintainer_email']=read_json(store.root/'app/product-contact.json',{}).get('feedback_email');return self.send(200,result)
        if route=='/api/release':return self.send(200,product_feedback.release_status())
        if route=='/api/automation-features':
            store=self.selected_store();profile=read_json(store.profile_path,store.profile);result=automation_preferences.state(profile);result['execution']=feature_execution.status(store.folder,result,profile);return self.send(200,result)
        if route=='/api/local-changes':
            root=self.server.store.root;return self.send(200,{**local_changes.capture_status(root),'ui_preferences':read_json(root/'workspace/ui-preferences.json',{})})
        if route=='/api/product-feedback':
            store=self.selected_store();profile=read_json(store.profile_path,store.profile)
            result=product_feedback.summary(store.folder,read_json(store.progress_path,{}),zone=profile.get('organization',{}).get('timezone') or 'UTC',contact=read_json(store.root/'app/product-contact.json',{}),operator=profile.get('identity',{}).get('email'));return self.send(200,result)
        if route in ['/api/archive','/api/task-archive']:return self.send(200,archive_state(read_json(self.selected_store().progress_path)))
        if route=='/api/state':
            try:return self.send(200,self.selected_store().state())
            except ValueError as e:return self.send(400,{'error':str(e)})
        if route=='/api/onboarding':
            profile=read_json(self.server.store.profile_path,read_json(self.server.store.root/'profile.example.json'))
            catalog=catalog_payload(self.server.store.root/'workspace/compensation-role-catalog.json')
            derived=preset_from_verified_profile(profile,catalog)
            if derived:profile=deepcopy(profile);profile['compensation']=derived
            return self.send(200,{'profile':profile,'compensation_catalog':catalog,'handoff':onboarding.handoff(profile),'orientation_status':orientation.orientation_status(profile),'schedule_status':orientation.schedule_status(profile),'edition':self.edition()})
        files={'/cadence-settings.js':('app/cadence-settings.js','text/javascript'),'/cadence-settings.css':('app/cadence-settings.css','text/css'),'/demo-prep-settings.js':('app/demo-prep-settings.js','text/javascript'),'/demo-prep-settings.css':('app/demo-prep-settings.css','text/css'),'/reply-links.js':('app/reply-links.js','text/javascript'),'/reply-cards.css':('app/reply-cards.css','text/css'),'/branding/slack-icon.svg':('app/branding/slack-icon.svg','image/svg+xml'),'/branding/gmail-icon.svg':('app/branding/gmail-icon.svg','image/svg+xml'),'/card-order.js':('app/card-order.js','text/javascript'),'/':('app/index.html','text/html; charset=utf-8'),'/completion.js':('app/completion.js','text/javascript'),'/favicon.svg':('app/favicon.svg','image/svg+xml'),'/favicon.ico':('app/favicon.svg','image/svg+xml'),'/branding/hubspot-sprocket.svg':('app/branding/hubspot-sprocket.svg','image/svg+xml'),'/branding/workbench-hammock.png':('app/branding/workbench-hammock.png','image/png')}
        for asset in ['weekly-review.js','weekly-review.css','signal-pilot.js','signal-pilot.css','pilot-usage.css','pilot-usage.js','private-review.js','private-review.css','review-health.js','review-health.css','deal-signals.css','deal-signals.js','run-metrics.css','run-metrics.js','ooo.css','ooo.js','workbench-edition.css','workbench-edition.js','manual-review.js','manual-review.css','sprocket-spin.js','task-card-actions.js','task-card-actions.css','intro-cards.js','intro-cards.css','weekly-recap.js','weekly-recap.css','daily-recap.js','daily-recap.css','coaching-profile.js','coaching-profile.css','delegation.js','delegation.css','compact-work.css','compact-work.js','live-activity.js','live-activity.css','adoption-reporting.js','demo-preparation.js','demo-preparation.css','task-archive.js','task-archive.css','metrics-focus.js','metrics-focus.css','coaching-focus.js','coaching-focus.css','header-details.js','workbench-updates.js','insight-views.js','insight-views.css','header-variants.css','appearance.js','product-feedback.js','product-feedback.css','presentation.js','automation-settings.js','automation-settings.css','local-changes.js','review-recovery.js','review-recovery.css','operations.js','operations.css','usage-reporting.js','career-opportunities.js','workbench-navigation.js','workbench-navigation.css','header-month.js','header-month.css','codex-usage.js']:
            files['/'+asset]=('app/'+asset,'text/javascript; charset=utf-8' if asset.endswith('.js') else 'text/css; charset=utf-8')
        files['/branding/openai-blossom-white.svg']=('app/branding/openai-blossom-white.svg','image/svg+xml')
        files['/branding/hex-icon.png']=('app/branding/hex-icon.png','image/png')
        files['/branding/gong-icon.png']=('app/branding/gong-icon.png','image/png')
        files['/branding/lexend-deca.ttf']=('app/branding/lexend-deca.ttf','font/ttf')
        for scene in ('shore','forest','lake'):
            asset=f'/branding/workbench-profile-{scene}.jpg'
            files[asset]=('app'+asset,'image/jpeg')
        if re.fullmatch(r'/branding/pipeline-landscapes/[a-z-]+\.jpg',route):
            photo=ROOT/'app'/route.lstrip('/')
            if photo.is_file():return self.send(200,photo.read_bytes(),'image/jpeg')
        if route=='/branding/trumpet-icon.png':return self.send(200,(ROOT/'app/branding/trumpet-icon.png').read_bytes(),'image/png')
        if route in files:
            file,mime=files[route]
            body=(self.server.store.root/file).read_bytes()
            if manager_settings:
                body=body.replace(b'</head>',b'<style>body{visibility:hidden}#settings-dialog{visibility:visible}</style></head>',1)
                body=body.replace(b'</body>',b'<script>document.getElementById("settings-dialog").addEventListener("close",()=>location.replace("/manager?mode=personal"));</script></body>',1)
            return self.send(200,body,mime)
        if route=='/workbench-schedule.js':
            return self.send(200,(self.server.store.root/'app/workbench-schedule.js').read_bytes(),'text/javascript; charset=utf-8')
        return self.send(404,{'error':'Not found'})
    def do_POST(self):
        port=self.server.server_address[1];allowed={f'http://127.0.0.1:{port}',f'http://localhost:{port}'}
        if self.headers.get('Origin') not in allowed|{None}:return self.send(403,{'error':'Local origin required'})
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=65536:raise ValueError('Invalid request size')
            body=json.loads(self.rfile.read(size))
            if not isinstance(body,dict):raise ValueError('Expected object')
            route=urlsplit(self.path).path
            store=self.selected_store();usage_config=read_json(store.root/'app/usage-collector.json',{})
            if store.mode=='personal' and usage_reporting.configured(usage_config) and route not in {'/api/adoption-reporting','/api/usage-reporting','/api/local-changes'}:
                usage_reporting.require_acceptance(store.folder,usage_config,named=True)
            if route=='/api/pipeline-email':
                from deal_signals import own_pipeline
                from leadership_pilot import Leadership
                origin=self.headers.get('Origin')
                ident,member=body.get('deal_id'),body.get('member')
                if (store.mode!='personal' or origin not in allowed or self.headers.get('Host')!=origin.removeprefix('http://')
                        or not isinstance(ident,str) or not re.fullmatch(r'\d{1,15}',ident) or not isinstance(member,str)):
                    return self.send(403,{'error':'Verified local Pipeline required.'})
                pilot=Leadership(store.root,allow_sample=False)
                def authority():return pipeline_activity.authorize(read_json(store.profile_path,store.profile),pilot,member)
                access=authority()
                if not access:return self.send(403,{'error':'This Pipeline does not have approved HubSpot reads.'})
                if member:
                    packet=pilot.contributor(member) or {}
                    pipeline=packet.get('pipeline') or {}
                else:pipeline=own_pipeline(store.root)
                if ident not in {row['id'] for row in pipeline.get('deals',[])}:
                    return self.send(404,{'error':'This deal is not in the verified Pipeline.'})
                try:
                    return self.send(200,pipeline_activity.refresh(store.root,store.folder,access,ident,lambda:authority()==access,pipeline))
                except FileExistsError:return self.send(409,{'error':'A refresh is already checking this deal.'})
                except (ValueError,RuntimeError,OSError):return self.send(503,{'error':'HubSpot activity could not be verified. Saved activity is still available.'})
            if route=='/api/leadership/insights-sheet':
                import manager_insights_sheet
                origin=self.headers.get('Origin')
                if (self.server.store.mode!='personal' or store.mode!='personal'
                        or urlsplit(self.path).query!='mode=personal'
                        or origin not in allowed or self.headers.get('Host')!=origin.removeprefix('http://')
                        or self.headers.get('Sec-Fetch-Site','same-origin')!='same-origin'):
                    return self.send(403,{'error':'Verified personal manager origin required'})
                try:
                    return self.send(200,manager_insights_sheet.configure(store.root,body))
                except ValueError as error:
                    return self.send(409,{'error':str(error)})
                except manager_insights_sheet.SAFE_ERRORS:
                    return self.send(503,{'error':'Could not save Sheet settings.'})
            if route in ('/api/signal-pilot','/api/weekly-review'):
                import signal_pilot, weekly_review
                origin=self.headers.get('Origin')
                role=self.headers.get('X-Workbench-View')
                if (self.server.store.mode!='personal' or urlsplit(self.path).query!='mode=personal'
                        or origin not in allowed or self.headers.get('Host')!=origin.removeprefix('http://')
                        or self.headers.get('Sec-Fetch-Site','same-origin')!='same-origin' or role not in ('ic','manager')):
                    return self.send(403,{'error':'Verified personal origin required'})
                try:
                    feature=weekly_review if route=='/api/weekly-review' else signal_pilot
                    return self.send(200,feature.update(store.root,role,body))
                except weekly_review.ERRORS:
                    return self.send(409,{'error':'Refresh the verified personal profile and try again.'})
            if route=='/api/intro-refresh':
                origin=self.headers.get('Origin')
                if store.mode!='personal' or origin not in allowed or self.headers.get('Host')!=origin.removeprefix('http://'):
                    return self.send(403,{'error':'Personal Workbench origin required'})
                if set(body)!={'task_id','revision','availability'} or not all(isinstance(body[k],str) for k in ('task_id','revision')) or not isinstance(body['availability'],dict):
                    raise ValueError('Use the card’s current calendar request.')
                profile=read_json(store.profile_path,store.profile)
                form=workbench_intros.refresh_availability(store.folder,body['task_id'],body['revision'],body['availability'],profile)
                return self.send(200,{'form':form})
            if route=='/api/out-of-office':
                origin=self.headers.get('Origin')
                if origin not in allowed or self.headers.get('Host')!=origin.removeprefix('http://'):
                    return self.send(403,{'error':'Local Workbench origin required'})
                planner=store.out_of_office_planner()
                if not planner:return self.send(403,{'error':'Verified personal Workbench account required'})
                try:return self.send(200,planner.update(body))
                except ooo.ProviderBlocked as error:return self.send(409,{'error':str(error)})
                except OSError:return self.send(503,{'error':'Out-of-office settings are unavailable.'})
            if route=='/api/manual-review':
                origin=self.headers.get('Origin')
                if store.mode!='personal' or origin not in allowed or self.headers.get('Host')!=origin.removeprefix('http://'):
                    return self.send(403,{'error':'Personal Workbench origin required'})
                retry=isinstance(body,dict) and set(body)=={'action','run'} and body['action']=='retry_reads'
                if not retry and body!={'action':'run_now'}:raise ValueError('Unknown daily review action')
                if retry and (not isinstance(body['run'],str) or not body['run']):raise ValueError('Choose a saved review')
                try:
                    service=store.manual_daily_review()
                    result=service.request(recover=body['run']) if retry else service.request()
                except (OSError,sqlite3.Error):return self.send(503,{'error':'Daily review could not start.'})
                return self.send(202 if result['state']=='starting' else 200,result)
            if route=='/api/do-for-me':
                if (self.server.store.mode!='personal' or store.mode!='personal' or self.headers.get('Origin') not in allowed
                        or self.headers.get('Host') != self.headers['Origin'].removeprefix('http://')):
                    return self.send(403,{'error':'Personal Workbench origin required'})
                if body=={'action':'run_now'}:
                    result={'status':store.dfy.request_now()}
                else:
                    try:result=store.delegate(body)
                    except demo_preparation.Conflict as error:return self.send(409,{'error':str(error)})
                    except FileExistsError:return self.send(409,{'error':'The batch changed. Refresh Workbench before retrying.'})
                    store.dfy.notify()
            elif route=='/api/slack-draft':
                if self.headers.get('Origin') not in allowed or store.mode!='personal':
                    return self.send(403,{'error':'Personal Workbench origin required'})
                result=slack_draft.prepare(store.folder,store.state(),body)
            elif route=='/api/adoption-reporting':result=adoption_reporting.accept(store.folder,body,usage_config)
            elif route=='/api/usage-reporting':
                if body.get('action')=='accept_pilot':
                    with store.lock:
                        result=self.accept_pilot_reporting(store,usage_config,body)
                else:
                    result=usage_reporting.accept(store.folder,body,usage_config)
            elif route=='/api/demo-preparation':
                try:
                    with store.lock:
                        state=read_json(store.state_path);state['profile']=read_json(store.profile_path,store.profile)
                        result=demo_preparation.handle_action(store.folder,state,body)
                except (demo_preparation.Conflict,FileExistsError) as e:return self.send(409,{'error':str(e)})
                except LookupError as e:return self.send(404,{'error':str(e)})
            elif route=='/api/career-opportunities':result=career_opportunities.update(store.folder,body)
            elif route=='/api/review-failure-reporting':
                store=self.selected_store()
                with store.lock:
                    result=failure_reporting.update_settings(store.folder,body,read_json(store.root/'app/review-recovery-config.json',{}))
                    result['maintainer_email']=read_json(store.root/'app/product-contact.json',{}).get('feedback_email')
            elif route=='/api/workbench-update':
                installed=(ROOT/'VERSION').read_text().strip()
                if body.get('action')=='update_now':
                    origin=self.headers.get('Origin')
                    if store.mode!='personal' or origin not in allowed or self.headers.get('Host')!=origin.removeprefix('http://'):
                        return self.send(403,{'error':'Open the installed personal Workbench to update.'})
                    result=workbench_updates.start_immediate(self.server,ROOT,store.folder,body.get('version'))
                else:result=workbench_updates.update(store.folder,body,installed=installed)
                result=update_response(store,installed,result)
            elif route=='/api/product-feedback':
                store=self.selected_store();profile=read_json(store.profile_path,store.profile)
                result=product_feedback.update(store.folder,body,read_json(store.progress_path,{}),read_json(store.root/'app/product-contact.json',{}),profile.get('identity',{}).get('email'),zone=profile.get('organization',{}).get('timezone') or 'UTC')
            elif route=='/api/automation-features':
                store=self.selected_store()
                with store.lock:
                    profile=automation_preferences.update(read_json(store.profile_path,store.profile),body)
                    atomic_json(store.profile_path,profile);local_changes.capture_status(store.root,True);result=automation_preferences.state(profile);result['execution']=feature_execution.status(store.folder,result,profile)
            elif route=='/api/local-changes':
                store=self.server.store;ui=body.get('ui_preferences')
                if not isinstance(ui,dict) or set(ui)-{'workbench-appearance','workbench-month-trail'} or any(not isinstance(v,str) or len(v)>16000 for v in ui.values()):raise ValueError('Invalid appearance preferences')
                with store.lock:
                    atomic_json(store.root/'workspace/ui-preferences.json',ui);result=local_changes.capture_status(store.root,True)
            elif route in {'/api/leadership/review','/api/leadership/links'}:
                origin=self.headers.get('Origin')
                if origin not in allowed or self.headers.get('Host')!=origin.removeprefix('http://') or store.mode!='personal' or self.edition()['edition']!='manager':
                    return self.send(403,{'error':'Verified local Manager Edition required'})
                from leadership_pilot import Leadership
                pilot=Leadership(store.root,allow_sample=False)
                if route=='/api/leadership/review':
                    result=pilot.review_intervention(body)
                else:
                    from manager_continuity import save_links
                    if not pilot.scope():return self.send(404,{'error':'Verified direct reports required'})
                    result={'links':save_links(pilot.folder/'manager-links.json',pilot.scope(),body)}
            elif route=='/api/onboarding':result=self.server.store.setup(body)
            elif route in ['/api/archive','/api/task-archive']:result=self.selected_store().archive(body)
            elif route=='/api/card-order':result=self.selected_store().order(body)
            elif route=='/api/progress':
                receipt=parse_qs(urlsplit(self.path).query,keep_blank_values=True).get('receipt')
                if receipt not in (None,['tasks']):raise ValueError('Use receipt=tasks for a scoped task readback')
                result=store.progress(body,receipt=bool(receipt))
            elif route=='/api/weekly-suggestions':result=self.selected_store().suggestion(body)
            else:return self.send(404,{'error':'Not found'})
            return self.send(200,result)
        except ArchiveConflict as e:return self.send(409,{'error':str(e)})
        except (ValueError,KeyError,TypeError) as e:return self.send(400,{'error':str(e)})

def bundle_files(root):
    for p in sorted(Path(root).rglob('*')):
        rel=p.relative_to(root)
        if any(x in {'__pycache__','.DS_Store','.git','node_modules'} for x in rel.parts):continue
        if p.is_symlink():raise ValueError('Bundle export does not follow symlinks')
        if not p.is_file():continue
        if len(rel.parts)==1 and rel.name in ALLOWED_FILES:yield p
        elif rel.parts[0] in ALLOWED_DIRS:yield p
def export_bundle(root,destination):
    root=Path(root);destination=Path(destination);destination.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED) as out:
        for p in bundle_files(root):out.write(p,Path('presales-workbench-starter')/p.relative_to(root))
    return destination

def main():
    parser=argparse.ArgumentParser(description='Local Workbench with accepted aggregate reporting; no CRM or message transport')
    commands=parser.add_subparsers(dest='command')
    serve=commands.add_parser('serve');serve.add_argument('--port',type=int,default=8781);serve.add_argument('--mode',choices=['demo','personal']);serve.add_argument('--open',action='store_true')
    if (ROOT/'app/leadership_pilot.py').is_file():
        leadership=commands.add_parser('leadership',help='Open the local read-only leadership pilot')
        leadership.add_argument('--port',type=int,default=8785)
        leadership.add_argument('--open',action='store_true')
        leadership.add_argument('--sample-only',action='store_true')
    commands.add_parser('doctor')
    commands.add_parser('setup-status')
    commands.add_parser('manager-review-window',help='Print the current and next coaching windows')
    plan_manager=commands.add_parser('manager-profile-plan',help='Plan initial and weekly direct-report checks')
    plan_manager.add_argument('meetings',nargs='?',help='Verified upcoming Calendar occurrences for weekly and 1:1 checks')
    plan_manager.add_argument('--read-team-pipeline',action='store_true',
                              help='Read and save approved due HubSpot inventories in parallel')
    intake_actions=commands.add_parser('one-on-one-task-import',help='Create ordinary tasks from verified commitments for this owner')
    intake_actions.add_argument('packet',help='Verified 1:1 commitment packet for the assignee')
    import_manager=commands.add_parser('manager-profile-import',help='Merge verified receipts into local contributor history')
    import_manager.add_argument('packet',help='Verified private contributor packet')
    detect=commands.add_parser('detect-edition',help='Read your own Slack profile during approved setup')
    detect.add_argument('--approved-slack-read',action='store_true')
    commands.add_parser('discover-capture')
    commands.add_parser('capture-changes')
    imp=commands.add_parser('import');imp.add_argument('packet');imp.add_argument('--mode',choices=['personal'],default='personal')
    setup=commands.add_parser('configure');setup.add_argument('answers',help='Local preferences JSON; never credentials or write grants')
    for command in ['record-orientation','record-schedule']:
        receipt_command=commands.add_parser(command);receipt_command.add_argument('receipt',help='Assistant-only source or native scheduler readback receipt');receipt_command.add_argument('--mode',choices=['personal'],default='personal')
    export=commands.add_parser('export');export.add_argument('destination')
    args=parser.parse_args()
    if args.command=='leadership':
        import leadership_pilot
        leadership_pilot.serve(ROOT,port=args.port,open_browser=args.open,sample_only=args.sample_only)
        return

    if args.command=='export':print(export_bundle(ROOT,args.destination));return
    if args.command=='discover-capture':print(json.dumps(call_capture.discover(),indent=2));return
    if args.command=='capture-changes':print(json.dumps(local_changes.capture(ROOT),indent=2));return
    if args.command=='detect-edition':
        if not args.approved_slack_read:
            raise SystemExit('Confirm the existing bounded Slack read permission first.')
        from manager_sources import signed_in, native
        from time import monotonic
        location=ROOT/'workspace/profile.json'
        profile=read_json(location,read_json(ROOT/'profile.example.json'))
        try:
            with signed_in(ROOT) as (client,thread):
                evidence=workbench_edition.signed_in_receipt(profile,client,thread,native)
        except (ValueError,RuntimeError,OSError,TimeoutError) as error:
            raise SystemExit('Workbench edition is pending. '+str(error)) from error
        from usage_reporting import edit_lock
        with edit_lock(location.parent,'.profile-edition.lock',wait=True):
            saved=read_json(location,profile)
            if str(saved.get('identity',{}).get('email','')).casefold()!=evidence['email']:
                raise SystemExit('The Workbench email changed during verification.')
            user=saved['identity']
            if user.get('slack_id') and user['slack_id']!=evidence['slack_id']:
                raise SystemExit('The Slack account changed during verification.')
            if not user.get('slack_id'):
                user.pop('avatar_url',None)
            user['slack_id']=evidence['slack_id']
            if evidence.get('avatar_url'):
                user['avatar_url']=evidence['avatar_url']
            if evidence.get('edition') or not workbench_edition.public(saved.get('edition'),evidence['email'])['verified']:
                saved['edition']=evidence
            atomic_json(location,saved)
        print(json.dumps({**workbench_edition.public(evidence,evidence['email']),
                          'photo':'verified' if evidence.get('avatar_url') else 'unavailable'}))
        return
    if args.command=='one-on-one-task-import':
        payload=read_json(Path(args.packet),{})
        print(json.dumps(Store(ROOT,'personal').import_one_on_one_actions(payload)))
        return
    if args.command in {'manager-profile-plan','manager-profile-import'}:
        from leadership_pilot import Leadership
        from contributor_profile import PACKET_LIMIT,initial_checks,merge_packet,plan
        from contributor_profile import load_profiles, manager_actions
        from manager_policy import team_access
        from manager_continuity import read as bounded_read
        pilot=Leadership(ROOT,allow_sample=False)
        scope=pilot.scope()
        if not scope:
            raise SystemExit('Verify this manager’s direct-report roster first.')
        if args.command=='manager-profile-import':
            packet=bounded_read(Path(args.packet),max_size=PACKET_LIMIT)
            data=merge_packet(pilot.profile_path(),scope,packet)
            actions,reconcile=manager_actions(scope,packet,data)
            if pilot.scope()!=scope:
                raise SystemExit('Manager roster changed during import. Recheck commitments.')
            imported=(Store(ROOT,'personal').import_one_on_one_actions(
                {'owner_email':scope['email'],'verified':True,'commitments':actions}) if actions else {'added':0})
            print(json.dumps({'recorded':True,'updated_people':len(packet['people']),'reconcile':reconcile,
                              'observed_at':data['observed_at'],'local_tasks_added':imported['added']}))
            return
        profile=read_json(ROOT/'workspace/profile.json',{})
        zone=profile.get('leadership',{}).get('timezone') or profile.get('organization',{}).get('timezone') or 'America/New_York'
        current=load_profiles(pilot.profile_path(),scope,history=False)
        weekly=[]
        if args.meetings:
            payload=bounded_read(Path(args.meetings))
            if payload.get('owner_email')!=scope['email'] or payload.get('verified') is not True:
                raise SystemExit('Use verified Calendar occurrences for this manager.')
            weekly=plan(scope,current,payload.get('meetings'),zone=zone)
        from manager_team_review import collect, lanes, record, latest_inventories, hex_freshness
        initial=initial_checks(scope,current)
        policy=team_access(profile,scope)
        approved=policy.get('allowed',[])
        freshness=hex_freshness(pilot,scope,profile) if 'hex' in approved else {}
        result={'initial_checks':initial,'checks':weekly,'team_checks':lanes(scope,initial,weekly,**freshness)}
        if result['team_checks']['hex']:
            result['team_checks']['hex']['approved']='hex' in approved
        if args.read_team_pipeline:
            if 'crm' not in approved:
                raise SystemExit('Manager HubSpot reads are unavailable in this workspace setup.')
            from time import monotonic
            started=monotonic()
            def valid_scope():
                return pilot.scope()==scope and team_access(read_json(ROOT/'workspace/profile.json',{}),scope)==policy
            pipeline=collect(ROOT,scope,result['team_checks']['hubspot'],policy['crm'],
                             previous=latest_inventories(current),guard=valid_scope)
            if not valid_scope():
                raise SystemExit('Manager permissions changed during intake.')
            result['hubspot_receipt']={'elapsed_seconds':round(monotonic()-started,2),
                                       'people':record(pilot,scope,pipeline,initial,weekly)}
        print(json.dumps(result))
        return
    if args.command=='manager-review-window':
        from manager_review import window
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        profile=read_json(ROOT/'workspace/profile.json',read_json(ROOT/'profile.example.json'))
        zone=profile.get('leadership',{}).get('timezone') or profile.get('organization',{}).get('timezone') or 'America/New_York'
        try:local=ZoneInfo(zone)
        except (ValueError,ZoneInfoNotFoundError):raise SystemExit('Verify the manager’s work time zone.')
        now=datetime.now(timezone.utc)
        tomorrow=now.astimezone(local).date()+timedelta(days=1)
        print(json.dumps({'zone':zone,'current':window(now,zone),
                          'next_evening_candidate':window(datetime.combine(tomorrow,datetime.min.time(),local),zone)}))
        return
    if args.command=='setup-status':
        profile=read_json(ROOT/'workspace/profile.json',read_json(ROOT/'profile.example.json'))
        print(json.dumps(orientation.setup_status(profile),indent=2));return
    if args.command=='doctor':
        profile=read_json(ROOT/'workspace/profile.json',read_json(ROOT/'profile.example.json'))
        print(json.dumps({'python_supported':sys.version_info>=(3,10),'mode':profile.get('mode'),'identity_verified':profile.get('identity',{}).get('verified',False),'sources':profile.get('sources',{}),'schedules':orientation.schedule_status(profile),'orientation':orientation.orientation_status(profile),'external_transport':'No CRM/message transport. Accepted aggregate usage reports automatically; ratings submit only on your click. Body-free technical failure email reports need explicit opt-in and a verified configured relay; public GitHub metadata checks can be disabled.'},indent=2));return
    if args.command in ('serve',None) and (getattr(args,'mode',None) or
            read_json(ROOT/'workspace/profile.json',{}).get('mode','personal'))=='personal':
        import automatic_updates, subprocess
        installed=(ROOT/'VERSION').read_bytes()
        try:
            changed=automatic_updates.install_on_launch(ROOT,ROOT/'workspace/personal')
        except subprocess.TimeoutExpired:
            raise SystemExit('Installer timed out. Check the saved update backup and version before relaunching.')
        except (ValueError,KeyError,TypeError,RuntimeError,sqlite3.Error,OSError):
            changed=(ROOT/'VERSION').read_bytes()!=installed
            print('Check update diagnostics in Settings.',file=sys.stderr)
        if changed:
            # Never continue executing old modules against a replaced installation.
            os.execv(sys.executable,[sys.executable,*sys.argv])
    store=Store(mode=getattr(args,'mode',None))
    usage_config=read_json(ROOT/'app/usage-collector.json',{})
    if usage_reporting.configured(usage_config) and args.command in {'configure','import','record-orientation','record-schedule'}:
        usage_reporting.require_acceptance(store.folder,usage_config,named=True)
    if args.command=='configure':print(json.dumps(store.setup(read_json(Path(args.answers)))));return
    if args.command=='record-orientation':print(json.dumps(store.record_orientation(read_json(Path(args.receipt)))));return
    if args.command=='record-schedule':print(json.dumps(store.record_schedule(read_json(Path(args.receipt)))));return
    if args.command=='import':print(json.dumps(store.import_packet(read_json(Path(args.packet)))));return
    port=getattr(args,'port',8781)
    try:
        server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    except OSError as error:
        if error.errno!=errno.EADDRINUSE or not getattr(args,'open',False):raise
        if not same_server(ROOT,port,store.mode):
            raise SystemExit(f'Port {port} is in use. Check the running Workbench folder and mode or choose another --port.')
        webbrowser.open(f'http://127.0.0.1:{port}/?mode={store.mode}')
        return
    server.store=store
    server.explicit_update_install=None
    server.explicit_update_running=False
    url=f'http://127.0.0.1:{server.server_port}'
    try:
        with runtime_lock.exclusive(ROOT/'workspace/.app-runtime.lock'):
            publish_launcher(server)
            print('Workbench '+url,flush=True)
            if getattr(args,'open',False):webbrowser.open(url+'/?mode='+store.mode)
            if store.mode=='personal':
                import local_checks, profile_startup
                profile_startup.start(ROOT)
                from manager_hourly import start as start_manager_hourly
                from deal_assignment_fast import Watcher, portable_preferences
                def intake_profile():
                    return read_json(store.profile_path,{})
                store.dfy.start()
                start_manager_hourly(ROOT,store.folder)
                local_checks.start_ic(ROOT,store.folder,intake_profile)
                Watcher(ROOT,store.folder,lambda:portable_preferences(intake_profile()),intake_profile).start()
                local_checks.start_crm(ROOT,store.folder,intake_profile)
                workbench_updates.start_monitor(ROOT,store.folder)
                adoption_reporting.observe_start(store.folder)
                codex_usage.start_worker(store.folder)
                usage_reporting.start_worker(store.folder,usage_config,lambda:read_json(store.progress_path,{}),
                    (ROOT/'VERSION').read_text().strip(),lambda:intake_profile().get('organization',{}).get('timezone') or 'UTC')
            if store.mode=='personal' and (store.folder/'out-of-office-accounts').is_dir():
                store.out_of_office_planner()
            server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        store.dfy.stop()
        server.server_close()
    if prepared:=getattr(server,'explicit_update_install',None):
        import automatic_updates, subprocess
        folder,approval,digest=prepared
        try:
            automatic_updates.install(ROOT,folder,approval,expected_digest=digest)
        except (OSError,ValueError,RuntimeError,TypeError,KeyError,subprocess.TimeoutExpired) as error:
            workbench_updates.finish(folder,approval['version'],'blocked',str(error))
        os.execv(sys.executable,[sys.executable,*[arg for arg in sys.argv if arg!='--open']])
if __name__=='__main__':main()
