"""Start one explicitly requested daily review through the signed-in Codex runner."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import shlex
import sqlite3
import subprocess
import sys
from uuid import uuid4
from zoneinfo import ZoneInfo

from codex_usage import DB_NAME
from dfy_runner import AppServer, cli_binary, profile_matches
from usage_reporting import edit_lock, read, save

RECEIPT = 'manual-review-latest.json'
LOCK = '.manual-review.lock'
START_GRACE = timedelta(seconds=60)
REVIEW_LIMIT = 1800
FINAL = {'completed', 'partial', 'failed', 'blocked', 'cancelled', 'expired'}
OUTCOME_ALIASES = {
    'complete':'completed', 'success':'completed', 'succeeded':'completed', 'verified_complete':'completed',
    'saved_partial':'partial', 'finished_partial':'partial', 'completed_partial':'partial',
    'completed_with_gaps':'partial', 'incomplete':'partial', 'not_completed':'partial', 'error':'failed',
}


def now():
    return datetime.now(timezone.utc)


def query(path, sql, params):
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=2)) as db:
        try:
            return db.execute(sql, params).fetchall()
        except sqlite3.OperationalError as exc:
            if 'no such table' not in str(exc):
                raise
            return []


def active_daily(folder, schedule_ids=(), *, observed=None, native_db=None):
    at = observed or now()
    bound = query(folder/DB_NAME, """SELECT start_at FROM daily_runs
        WHERE state='active' AND julianday(start_at)<=julianday(?) AND julianday(expires_at)>julianday(?)
        ORDER BY julianday(start_at) DESC LIMIT 1""", (at.isoformat(), at.isoformat()))
    if bound:
        return bound[0][0]
    if schedule_ids:
        path = native_db or Path.home()/'.codex/sqlite/codex.db'
        lower = int((at-timedelta(minutes=30)).timestamp()*1000)
        positions = ','.join('?' for _ in schedule_ids)
        rows = query(path, f"""SELECT created_at FROM automation_runs WHERE automation_id IN ({positions})
            AND status='IN_PROGRESS' AND created_at>=? AND updated_at>=created_at
            ORDER BY created_at DESC LIMIT 1""", (*schedule_ids,lower))
        if rows:
            return datetime.fromtimestamp(rows[0][0]/1000,timezone.utc).isoformat()
    return None


def daily_job_ids(profile):
    return tuple(job['native_id'] for job in profile.get('schedules',{}).get('jobs',[])
                 if isinstance(job,dict) and job.get('kind')=='daily' and job.get('provider')=='codex'
                 and isinstance(job.get('native_id'),str))


class ManualReview:
    def __init__(self, root, folder, email, script, runbook, schedule_ids=(), *, disabled_reason=''):
        self.root = Path(root).resolve()
        self.folder = Path(folder).resolve()
        self.email = email
        self.script = script
        self.runbook = runbook
        self.schedule_ids = tuple(schedule_ids)
        self.path = self.folder/RECEIPT
        self.disabled_reason = disabled_reason

    def availability(self):
        if self.disabled_reason:
            return self.disabled_reason
        if not self.email:
            return 'Verify your work account in Settings to run a daily review.'
        if not cli_binary():
            return 'Codex is unavailable. Open the signed-in Work app and try again.'
        if not all((self.root/path).is_file() for path in (self.script,self.runbook)):
            return 'The daily review files are unavailable in this installation.'
        return ''

    def status(self):
        message = self.availability()
        saved = read(self.path,{})
        started = self._starting(saved)
        try:
            with edit_lock(self.folder,LOCK):
                held = False
        except FileExistsError:
            held = True
        if saved.get('state')=='starting' and (started or held):
            state = 'starting'
        elif saved.get('state')=='running' and held:
            state = 'running'
        else:
            active = active_daily(self.folder,self.schedule_ids)
            if active:
                return {'state':'active','active':True,'available':not message,'started_at':active,
                        'message':'A daily review is already running.'}
            state = 'interrupted' if saved.get('state') in {'starting','running'} else saved.get('state','idle')
        return {'state':state,'active':state in {'starting','running'},'available':not message,
                'started_at':saved.get('started_at'),'finished_at':saved.get('finished_at'),
                'message':message or ('The previous review ended without a saved outcome. Check the daily review before retrying.'
                                     if state=='interrupted' else saved.get('message',''))}

    def _starting(self, saved):
        if saved.get('state')!='starting':
            return False
        try:
            elapsed = now()-datetime.fromisoformat(saved['started_at'])
            return timedelta() <= elapsed <= START_GRACE
        except (KeyError,TypeError,ValueError):
            return False

    def request(self):
        problem = self.availability()
        if problem:
            return {'state':'unavailable','message':problem}
        try:
            with edit_lock(self.folder,LOCK):
                if self._starting(read(self.path,{})) or active_daily(self.folder,self.schedule_ids):
                    return {'state':'active','message':'A daily review is already running.'}
                run = 'manual-daily-'+uuid4().hex
                start = {'run_id':run,'state':'starting','started_at':now().isoformat()}
                save(self.path,start)
                try:
                    subprocess.Popen([sys.executable,str(Path(__file__).resolve()),str(self.root),str(self.folder),
                                      self.email,self.script,self.runbook,run,*self.schedule_ids], cwd=self.root,
                                     stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                     start_new_session=True)
                except OSError:
                    final = {**start,'state':'failed','finished_at':now().isoformat(),
                             'message':'The Codex review worker could not start.'}
                    save(self.path,final)
                    return {'state':'failed','message':final['message']}
                return {'state':'starting','message':'Starting the daily review…'}
        except FileExistsError:
            return {'state':'active','message':'A daily review is already running.'}

    def prompt(self,run):
        command = shlex.join([sys.executable,self.script])
        return f'''Run the actual Workbench daily review in this worktree. The user has clicked Run daily review. Stable run ID: {run}.
Read AGENTS.md and {self.runbook} for the normal personal daily workflow, local profile and source scope. This is the user-requested manual backstop. Reuse completed phases and verify only new or changed evidence since the last review. Follow the normal review time limits, source and final delta checks, task reconciliation, checkpoint, and saved review/recap paths. Use manual closeout provenance where the runbook expects it.
Before source reads or business work, run {command} daily-start --run {run}. If it reports an active workspace daily review, stop without starting a second audit. After genuine progress use daily-heartbeat with that same ID. Always save the actual daily-finish outcome with that ID, even on partial or blocked exits. Run usage-send as specified by the existing runbook under the user's saved reporting terms. A usage measurement gap does not prove review failure or completion. Only call a review complete after saving and verifying actual workflow coverage and its normal readback.
For an individual-contributor review with Slack approved and enabled, start the native slack_daily_scan.py intake described in the runbook while the other sources are being checked. Use the verified mapped channel IDs and known unresolved thread roots for the initial window. Reuse the saved result, then verify exact uncovered scopes and the final delta. If the helper cannot run, record the invocation failure and continue on the approved connector path with the same coverage requirements.
For a verified Manager Edition, use the daily runbook manager review plan to start the scoped HubSpot inventory and single team Hex read concurrently with the other sources. Document any unavailable source and keep completed report lanes.
Use verified native Work connectors and approved local capture. In this background turn leave any browser-only or interactive approval gaps visible for the user. This click requests the existing review only. Respect the user's current flags and existing specific authorization for any external writes. Keep unauthorized actions as local drafts or proposals, leave queued DFY execution in its own runner, and leave schedules and software updates to their existing flows. Preserve user edits, unread Slack boundaries, partial work and verified outcomes. Do not retry uncertain external actions.'''

    def run(self,run):
        with edit_lock(self.folder,LOCK,wait=True):
            receipt = read(self.path,{})
            if receipt.get('run_id')!=run or receipt.get('state')!='starting':
                return
            thread = None
            turn_state = None
            try:
                if active_daily(self.folder,self.schedule_ids):
                    self._finish(receipt,'blocked','Another daily review started first. Check its results before retrying.')
                    return
                with AppServer(cli_binary(),self.root) as client:
                    thread = client.start_thread(persistent=True)
                    if not profile_matches(client.tool(thread,'gmail.get_profile',{}),self.email):
                        self._finish(receipt,'blocked','The signed-in Gmail account did not match this Workbench.')
                        return
                    save(self.path,{**receipt,'state':'running'})
                    turn_state = client.turn(thread,self.prompt(run),effort='high',timeout=REVIEW_LIMIT)
            except (OSError,RuntimeError,TimeoutError,ValueError,KeyError,TypeError,sqlite3.Error,subprocess.SubprocessError):
                pass
            try:
                outcome = self._observed_outcome(run,thread,turn_state)
            except (OSError,ValueError,sqlite3.Error,subprocess.TimeoutExpired):
                outcome = None
            if outcome in FINAL:
                messages={'completed':'Daily review complete.','partial':'Daily review ended with gaps.','expired':'Daily review timed out. Check the saved progress.',
                          'blocked':'Daily review blocked. Check the saved review for details.',
                          'failed':'Daily review stopped. Check the saved progress.',
                          'cancelled':'Daily review cancelled.'}
                self._finish(receipt,outcome,messages[outcome])
            else:
                self._finish(receipt,'failed','Codex stopped without a verified review outcome. Check the saved progress before retrying.')

    def _observed_outcome(self,run,thread,turn_state):
        saved = self._saved_outcome(run)
        if saved == 'completed':
            from review_budget import unresolved
            if unresolved(self.folder, run):
                saved = 'partial'
        if not thread:
            return saved
        recorded = query(self.folder/DB_NAME,'SELECT state FROM daily_runs WHERE run_id=? AND thread_id=?',(run,thread))
        if recorded and recorded[0][0]=='active':
            # Finalize only a real review that this exact thread started. A model
            # marking its turn complete is not a successful business closeout.
            import os
            state = saved or ('partial' if turn_state=='completed' else 'failed')
            subprocess.run([sys.executable,self.script,'daily-finish','--run',run,'--state',state],cwd=self.root,
                           env={**os.environ,'CODEX_THREAD_ID':thread},capture_output=True,timeout=45,check=False)
            recorded = query(self.folder/DB_NAME,'SELECT state FROM daily_runs WHERE run_id=? AND thread_id=?',(run,thread))
        state = recorded[0][0] if recorded else None
        if saved:
            return saved
        return 'partial' if state=='completed' else state

    def _saved_outcome(self,run):
        from review_recovery_adapter import verified_daily_runs
        at = now()
        sealed = verified_daily_runs(self.folder,at).get(run)
        if sealed:
            return sealed['state']
        profile = read(self.root/'workspace/profile.json', {})
        settings = profile.get('schedules', {})
        key = settings.get('timezone') if settings.get('timezone_verified') is True else None
        try:
            zone = ZoneInfo(key or profile.get('organization', {}).get('timezone') or 'America/New_York')
        except (KeyError, ValueError, TypeError):
            return None
        for day in {at.astimezone(zone).date(),(at-timedelta(minutes=32)).astimezone(zone).date()}:
            prefix = self.folder/'daily-reviews'/day.isoformat()
            review = read(prefix.with_suffix('.json'),{})
            marker = read(prefix.with_suffix('.run.json'),{})
            if review.get('run_id')!=run or marker.get('run_id')!=run:
                continue
            outcomes = [row.get('status') or row.get('state') for row in (review,marker)]
            outcomes = [OUTCOME_ALIASES.get(outcome,outcome) for outcome in outcomes]
            finish = review.get('finished_at')
            if (outcomes[0]==outcomes[1] and outcomes[0] in FINAL and finish
                    and finish==marker.get('finished_at') and datetime.fromisoformat(finish)<=at):
                return outcomes[0]
        return None

    def _finish(self,receipt,state,message):
        save(self.path,{**receipt,'state':state,'finished_at':now().isoformat(),'message':message})


def live_status(activity, manual):
    if not manual.get('active') or (manual['state']=='active' and activity.get('active')):
        return {**activity,'manual_review':manual}
    notice = 'Starting the daily review' if manual['state']=='starting' else 'Reviewing Workbench activity'
    return {'kind':'Daily Review','active':True,'started_at':manual['started_at'],
            'updates':list(dict.fromkeys([notice,*activity.get('updates',[])]))[:4],'manual_review':manual}


if __name__=='__main__':
    root,folder,email,script,runbook,run,*schedule_ids = sys.argv[1:]
    if re.fullmatch(r'manual-daily-[a-f0-9]{32}',run):
        ManualReview(root,folder,email,script,runbook,schedule_ids).run(run)
