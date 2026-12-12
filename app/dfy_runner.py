"""Launch one scoped DFY batch in the signed-in Codex app server."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from queue import Empty, Full, Queue
import shutil
import shlex
import subprocess
from threading import Thread
from time import monotonic
from uuid import uuid4

from usage_reporting import read, save
from frontier_model import FALLBACK, resolve

BUNDLED_CLI = Path('/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex')
MODEL = FALLBACK
SETTINGS = 'dfy-runner.json'
LATEST = 'dfy-runner-latest.json'
CONNECTORS = frozenset({
    'slack.slack_read_user_profile', 'gmail.get_profile', 'google_calendar.get_profile',
    'google_drive.get_profile', 'hubspot.get_user_details',
})


def cli_binary():
    return str(BUNDLED_CLI) if BUNDLED_CLI.is_file() else shutil.which('codex')


class AppServer:
    def __init__(self, binary, root, *, options=()):
        self.binary = binary
        self.root = root
        self.options = tuple(options)
        self.inbox = Queue(maxsize=128)
        self.sequence = 0

    def __enter__(self):
        self.process = subprocess.Popen(
            [self.binary, *self.options, 'app-server', '--listen', 'stdio://'], cwd=self.root,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, start_new_session=True,
        )
        Thread(target=self._read, name='dfy-codex-output', daemon=True).start()
        try:
            self.call('initialize', {'clientInfo': {'name': 'workbench_dfy', 'version': '1'},
                                     'capabilities': {'experimentalApi': True}})
            self._send({'method': 'initialized'})
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *_):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)
        self.process.stdin.close()
        self.process.stdout.close()

    def _read(self):
        try:
            for line in self.process.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                self.inbox.put(event, timeout=3)
        except (OSError, ValueError, Full):
            pass
        finally:
            try:
                self.inbox.put_nowait(None)
            except Full:
                pass

    def _send(self, message):
        self.process.stdin.write(json.dumps(message) + '\n')
        self.process.stdin.flush()

    def _next(self, deadline):
        try:
            event = self.inbox.get(timeout=max(0, deadline - monotonic()))
        except Empty as error:
            raise TimeoutError('Codex did not respond within the DFY time limit.') from error
        if event is None:
            raise RuntimeError('The Codex app server disconnected.')
        if 'method' in event and 'id' in event:
            # Automatic approvals are handled by Codex. A client-side request has
            # no unattended approver. Close this run and return the scoped blocker.
            raise RuntimeError('Codex requested approval in its client.')
        return event

    def call(self, method, args, timeout=40):
        self.sequence += 1
        self._send({'method': method, 'id': self.sequence, 'params': args})
        deadline = monotonic() + timeout
        while True:
            event = self._next(deadline)
            if event.get('id') == self.sequence:
                if 'result' not in event:
                    raise RuntimeError(f'Codex could not complete {method}.')
                return event['result']

    def start_thread(self, *, canary=False, persistent=False, frontier=False):
        model = resolve(self) if frontier or not canary else MODEL
        result = self.call('thread/start', {
            'cwd': str(self.root), 'ephemeral': not persistent, 'model': model,
            'sandbox': 'read-only' if canary else 'workspace-write',
            'approvalPolicy': 'on-request', 'approvalsReviewer': 'auto_review',
        })
        self.last_started_model = result.get('model') or model
        return result['thread']['id']

    def tool(self, thread, name, args):
        data = self.call('mcpServer/tool/call', {
            'threadId': thread, 'server': 'codex_apps', 'tool': name, 'arguments': args,
        })
        if data.get('isError') is True:
            raise RuntimeError('A required Work connector call returned an error.')
        return data

    def turn(self, thread, prompt, *, effort, timeout, collect=None, collect_usage=None):
        out = self.call('turn/start', {
            'threadId': thread, 'input': [{'type': 'text', 'text': prompt, 'text_elements': []}],
            'effort': effort,
        })
        turn = out['turn']['id']
        deadline = monotonic() + timeout
        while True:
            event = self._next(deadline)
            details = event.get('params', {})
            if details.get('turnId') not in (None, turn) or details.get('threadId') not in (None, thread):
                continue
            if event.get('method') == 'item/completed' and collect:
                collect(details.get('item', {}))
            if event.get('method') == 'thread/tokenUsage/updated' and collect_usage:
                counters = details.get('tokenUsage', {}).get('total', {})
                fields = ('inputTokens', 'cachedInputTokens', 'outputTokens', 'reasoningOutputTokens', 'totalTokens')
                collect_usage({field: counters[field] for field in fields
                               if type(counters.get(field)) is int and counters[field] >= 0})
            if event.get('method') == 'turn/completed' and details.get('turn', {}).get('id') == turn:
                return details['turn'].get('status')


def profile_matches(result, email):
    structured = result.get('structuredContent') or {}
    if structured.get('email', '').casefold() == email.casefold():
        return True
    for item in result.get('content', []):
        if item.get('type') != 'text':
            continue
        try:
            record = json.loads(item['text'])
        except (ValueError, KeyError):
            continue
        if isinstance(record, dict) and str(record.get('email', '')).casefold() == email.casefold():
            return True
    return False


def canary(root, email, *, binary=None):
    """Run an ephemeral read-only agent turn and verify actual native tool events."""
    results = {}
    count_unexpected = 0

    def collect(item):
        nonlocal count_unexpected
        if item.get('type') in {'commandExecution', 'fileChange'}:
            count_unexpected += 1
        if item.get('type') != 'mcpToolCall':
            return
        name = item.get('tool')
        value = item.get('result') or {}
        if (item.get('server') != 'codex_apps' or name not in CONNECTORS):
            count_unexpected += 1
            return
        results[name] = (item.get('status') == 'completed' and not item.get('error')
                         and value.get('isError') is not True)

    with AppServer(binary or cli_binary(), root) as client:
        thread = client.start_thread(canary=True)
        identity = profile_matches(client.tool(thread, 'gmail.get_profile', {}), email)
        if not identity:
            raise RuntimeError('The signed-in Gmail account does not match Workbench.')
        status = client.turn(thread, '''Read-only Workbench DFY connector test. Do exactly these
five native Work connector calls, using deferred tool discovery if needed:
slack.slack_read_user_profile with no user_id and concise output,
gmail.get_profile, google_calendar.get_profile, google_drive.get_profile,
and hubspot.get_user_details with only USER_INFORMATION. Call each one and
collect all results. Do not use shell, browser, private search, or any write
or message send. Return only the successful connector names and failures.''',
                             effort='low', timeout=160, collect=collect)
    return {'status': status, 'identity_verified': identity, 'native': results,
            'unexpected_tools': count_unexpected,
            'passed': status == 'completed' and identity and count_unexpected == 0
                      and set(results) == CONNECTORS and all(results.values())}


def verified_settings(root, folder, email):
    try:
        config = read(folder / SETTINGS, {})
        runs = config.get('canaries', {})
        binary = cli_binary()
        if (not binary or config.get('workspace') != str(root) or config.get('email') != email
                or config.get('mode') != 'verified_local' or config.get('binary') != binary
                or set(runs) != {'deadline', 'run_now'}
                or not all(run.get('passed') is True and set(run.get('native', {})) == CONNECTORS
                           and all(run['native'].values()) for run in runs.values())):
            return None
        return binary
    except (OSError, ValueError, TypeError, AttributeError):
        return None


class Runner:
    def __init__(self, root, folder, queue, email, script, runbook):
        self.root, self.folder, self.queue = root, folder, queue
        self.email, self.script, self.runbook = email, script, runbook

    def __call__(self, ids):
        initial = self.queue.entries(self.folder)['items']
        initial = {ident:initial.get(ident,{}).get('queued_at') for ident in ids}
        binary = verified_settings(self.root, self.folder, self.email)
        run = 'dfy-' + uuid4().hex
        started = datetime.now(timezone.utc).isoformat()
        receipt = {'run_id': run, 'started_at': started, 'state': 'running', 'task_count': len(ids)}
        save(self.folder / LATEST, receipt)
        issue = None
        try:
            if not binary:
                raise RuntimeError('The verified Codex runner is unavailable.')
            with AppServer(binary, self.root) as client:
                thread = client.start_thread()
                if not profile_matches(client.tool(thread, 'gmail.get_profile', {}), self.email):
                    raise RuntimeError('The signed-in work account changed.')
                result = client.turn(thread, self.prompt(run, ids), effort='high', timeout=1200)
                if result != 'completed':
                    issue = 'Codex stopped before confirming the outcome.'
        except (OSError, RuntimeError, TimeoutError, KeyError, TypeError):
            issue = 'Codex lost its connection, timed out, or required client approval.'
        for ident in ids:
            row = self.queue.entries(self.folder)['items'].get(ident, {})
            if row.get('run') == run and row.get('status') == 'running':
                try:
                    self.queue.transition(self.folder, ident, 'finish', run=run)
                except ValueError:
                    self.queue.transition(self.folder, ident, 'block', run=run, reason=(
                        (issue or 'The DFY job ended without verified completion.')
                        + ' Check the exact prior outcome before retrying any external action.'))
            elif row.get('status')=='queued' and row.get('queued_at')==initial[ident]:
                try:self.queue.transition(self.folder,ident,'block_unclaimed',run=initial[ident],
                    reason=issue or 'Codex finished without claiming this task. Review it and try again.')
                except ValueError:pass
        rows = self.queue.entries(self.folder)['items']
        counts = {state: sum(rows.get(ident, {}).get('status') == state for ident in ids)
                  for state in ('queued', 'blocked', 'complete')}
        save(self.folder / LATEST, {**receipt, 'state': 'needs_attention' if counts['queued'] or counts['blocked'] else 'finished',
                                  'finished_at': datetime.now(timezone.utc).isoformat(), 'counts': counts,
                                  **({'error': issue} if issue else {})})

    def prompt(self, run, ids):
        only = shlex.join(arg for ident in ids for arg in ('--only', ident))
        return f'''Execute a Workbench DFY batch in {self.root}. Its scoped approval is
limited to the existing queue rows named below. Read {self.runbook} and applicable
tool instructions. This is a DFY batch only, with no daily review or usage reporting.
Coordinator run ID: {run}
Exact task IDs, oldest first: {json.dumps(ids, ensure_ascii=False)}
Run python3 {self.script} ready {only} to see only the current
rows in this dispatch. Skip IDs no longer queued and exclude every other task. Use
this run ID for each claim and finish or block. Claim successfully before using
the task prompt, current edited message or authorization. Use the verified
native Work connectors first. Verify the current target, account, latest state,
the scope of any authorized write and existing intent/readback receipts. Honor
all connector and Codex approvals. Do not open or use computer use from this
unattended run. Do not retry an uncertain external action. Use up to three
independent Slack submissions only where the saved approvals and target checks
allow it. Use receipt=tasks on progress writes with delegation_run: {run}.
Check every original task in the saved result. Use the normal
completion and native readback rules, then finish only the exact completed claim.
Block task-specific access, approval, input or verification gaps promptly with
the exact reason. Finish the requested batch and summarize compactly.'''


def qualify(root, folder, queue, email, *, check=canary):
    """Test both triggers with disposable items before saving local activation."""
    binary = cli_binary()
    if not binary:
        raise RuntimeError('Install and sign in to Codex before testing the DFY runner.')
    proofs = {}
    from tempfile import TemporaryDirectory
    from delegation_dispatch import BATCH_WINDOW, Dispatcher

    for trigger in ('deadline', 'run_now'):
        with TemporaryDirectory(prefix='workbench-dfy-check-') as temporary:
            test_folder = Path(temporary)
            now = datetime.now(timezone.utc)
            queued_at = now - BATCH_WINDOW if trigger == 'deadline' else now
            ident = 'dfy-read-only-canary'
            save(test_folder / queue.FILE, {'version': 1, 'items': {ident: {
                'task_id': ident, 'title': 'Read-only Workbench test', 'prompt': 'Connector check',
                'status': 'queued', 'queued_at': queued_at.isoformat(),
            }}})
            launches = []

            def test_run(ids):
                if ids != (ident,):
                    raise RuntimeError('The runner selected work outside the test queue.')
                queue.transition(test_folder, ident, 'claim', run=trigger)
                proof = check(root, email, binary=binary)
                launches.append(proof)
                if not proof.get('passed'):
                    raise RuntimeError(f'{trigger} connector checks did not pass. The scheduled check is still available.')
                save(test_folder / 'progress.json', {'tasks': {ident: {
                    'done': True, 'provenance': 'verified_read_only_test',
                }}})
                queue.transition(test_folder, ident, 'finish', run=trigger)

            worker = Dispatcher(test_folder, queue, test_run)
            if worker.dispatch_due(now=now - timedelta(seconds=1)):
                raise RuntimeError('The queued test started before its deadline.')
            if trigger == 'run_now' and worker.request_now() != 'requested':
                raise RuntimeError('The test Run now request did not reach the dispatcher.')
            if not worker.dispatch_due(now=now) or worker.dispatch_due(now=now):
                raise RuntimeError('The test batch did not launch exactly once.')
            if len(launches) != 1 or queue.entries(test_folder)['items'][ident]['status'] != 'complete':
                raise RuntimeError('The test queue did not clear after verified completion.')
            proofs[trigger] = launches[0]

    receipt = {'workspace': str(root), 'email': email, 'binary': binary,
               'mode': 'verified_local', 'canaries': proofs,
               'verified_at': datetime.now(timezone.utc).isoformat()}
    save(folder / SETTINGS, receipt)
    return {'runner': 'verified', 'checks': sorted(proofs), 'scheduled_job_changed': False,
            'next': 'Restart your Workbench and verify the batch reports the local runner ready.'}
