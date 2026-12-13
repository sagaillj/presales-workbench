"""Bounded read admission using local, account-specific provider health.

Never replay a request here. The scheduler already owns the one allowed retry.
Only structured transport metadata and elapsed time affect concurrency.
"""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from email.utils import parsedate_to_datetime
from hashlib import sha256
from math import isfinite
from pathlib import Path
from random import uniform
from threading import RLock
from time import monotonic, time
from urllib.error import HTTPError

from dfy_runner import AppServer
from usage_reporting import edit_lock, read, save

MAX_WIDTH = 3
STALE = 1800
SLOW_SECONDS = 3
HEALTHY = 4


class Deferred(RuntimeError):
    """The source needs a later eligible slot. No request was sent."""


def pressure(reply, now):
    """Return a retry floor in seconds, or None for unrelated data or errors."""
    if not isinstance(reply, dict):
        return None
    # Never parse free-form text, messages or retrieved CRM properties for controls.
    info = reply.get('structuredContent') if reply.get('isError') else {}
    blocks = [r for r in (reply, reply.get('error'), reply.get('_meta'), info)
              if isinstance(r, dict)]
    limited = any(str(row.get(name)) in ('429','503','rate_limited','ratelimited','RATE_LIMITED')
                  for row in blocks for name in ('status','statusCode','code','error'))
    hints = []
    for row in blocks:
        h = row.get('headers')
        if isinstance(h, dict):
            hints.extend(v for k,v in h.items() if str(k).casefold() == 'retry-after')
        hints.extend(row.get(k) for k in ('retry_after','retryAfter','Retry-After'))
    if not (limited or (reply.get('isError') and any(h is not None for h in hints))):
        return None
    delay = 0
    for hint in hints:
        if hint is None or isinstance(hint, bool):
            continue
        try:
            seconds = float(hint)
        except (TypeError, ValueError, OverflowError):
            try:
                stamp = parsedate_to_datetime(str(hint))
                seconds = stamp.timestamp() - now if stamp and stamp.tzinfo else 0
            except (TypeError, ValueError, OSError, OverflowError):
                continue
        if isfinite(seconds):
            delay = max(delay, min(seconds, 86400))
    return delay


class Capacity:
    """Share throttling across readers of one source, never across accounts."""

    def __init__(self, folder, email, *, portal=None, workspace=None, clock=time, preview=False):
        self.folder = Path(folder)/'adaptive-reads' if folder else None
        self.clock, self.preview = clock, preview
        self.lock = RLock()
        self.memory = {}
        self.keys = {source:sha256(repr((email.casefold(),source,str(tenant))).encode()).hexdigest()
                     for source,tenant in [('hubspot',portal),('slack',workspace),('gmail',None),
                                           ('google_calendar',None),('assignment',portal)]}

    def _load(self, key, now):
        row = self.memory.get(key, {})
        if self.folder:
            try:
                row = read(self.folder/(key+'.json'), row)
            except (OSError, ValueError):
                pass
        try:
            if not (isinstance(row,dict) and type(row['width']) is int and 1<=row['width']<=MAX_WIDTH and
                    type(row['ok']) is int and 0<=row['ok']<HEALTHY and
                    type(row['failures']) is int and 0<=row['failures']<=6 and
                    0<=row['at']<=now and 0<=row['until']<=now+86400 and
                    now < max(row['at']+STALE,row['until']+STALE)):
                return {}
        except (KeyError, TypeError, OverflowError):
            return {}
        return row

    def width(self, source):
        with self.lock:
            now = self.clock()
            row = self._load(self.keys[source],now)
            return 0 if row.get('until',0)>now else row.get('width', MAX_WIDTH)

    def cooldown(self, source):
        with self.lock:
            now = self.clock()
            return max(0,self._load(self.keys[source],now).get('until',0)-now)

    def observe(self, source, outcome, floor=0, *, began=None):
        """Back off immediately. Only post-pressure fast reads can raise the limit."""
        if self.preview:
            return
        key = self.keys[source]
        def update():
            now = self.clock()
            old = self._load(key,now)
            width = old.get('width', MAX_WIDTH)
            until = old.get('until',0)
            failures = old.get('failures',0)
            ok = 0
            if outcome == 'fast':
                if not old or until>now or (began is not None and began < old['at']):
                    return
                ok = old['ok']+1
                if ok >= HEALTHY:
                    ok,width,failures = 0,min(MAX_WIDTH,width+1),0
            elif outcome == 'slow':
                width = max(1,width-1)
            elif outcome in ('throttled','timeout'):
                width = 1
                # Simultaneous failures form one pressure incident.
                if until<=now:
                    failures = min(6,failures+1)
                    base = min(300, (15 if outcome=='throttled' else 3)*2**(failures-1))
                    until = now+base+uniform(0,base/5)
                until = max(until,now+floor)
            else:
                return
            row = dict(at=now,until=until,width=width,ok=ok,failures=failures)
            self.memory[key] = row
            if self.folder:
                save(self.folder/(key+'.json'),row)
        with self.lock:
            if not self.folder:
                update()
                return
            # Healthy steady state requires neither a lock file nor a write.
            if outcome=='fast' and self._load(key,self.clock()).get('width',MAX_WIDTH)==MAX_WIDTH:
                return
            try:
                with edit_lock(self.folder,key+'.lock',wait=True):
                    update()
            except OSError:
                # A diagnostic storage problem cannot invalidate a source read.
                self.folder = None
                update()

    def bound(self, client, deadline, current):
        return _Client(self, client, deadline, current)


class _Client:
    """Observe native reads only. Each worker retains its independent app server."""
    def __init__(self, health, client, deadline, current):
        self.health, self.client, self.deadline, self.current = health, client, deadline, current

    def __getattr__(self, key):
        return getattr(self.client,key)

    def _read(self, name, request):
        source = name.partition('.')[0]
        if not self.health.width(source) or not self.current():
            raise Deferred('Source cooling down or scope changed.')
        remaining = self.deadline - monotonic()
        if remaining <= .2:
            raise Deferred('Source read deadline reached.')
        began, start = self.health.clock(), monotonic()
        try:
            result = request(remaining)
        except HTTPError as exc:
            delay = pressure({'status':exc.code, 'headers':dict(exc.headers or {})},self.health.clock())
            if delay is not None:
                self.health.observe(source,'throttled',delay)
            raise
        except (TimeoutError, ConnectionError):
            self.health.observe(source,'timeout')
            raise
        floor = pressure(result,self.health.clock())
        if floor is not None:
            self.health.observe(source,'throttled',floor)
            raise Deferred('Provider requested a later read.')
        if not self.current() or monotonic() >= self.deadline:
            raise Deferred('Read exceeded its scope or deadline.')
        if isinstance(result,dict) and result and not (result.get('isError') or result.get('error')):
            if monotonic()-start >= SLOW_SECONDS:
                self.health.observe(source,'slow')
            elif not name.endswith(('.get_profile','.get_user_details','.slack_read_user_profile')):
                self.health.observe(source,'fast',began=began)
        return result

    def turn(self, thread, prompt, *, timeout, **kwargs):
        remaining = self.deadline - monotonic()
        if remaining < 1 or not self.current():
            raise Deferred('Turn no longer authorized or out of time.')
        return self.client.turn(thread,prompt,timeout=min(timeout,remaining),**kwargs)

    def call(self, method, params, timeout=40):
        if method != 'mcpServer/tool/call':
            return self.client.call(method,params,timeout=timeout)
        return self._read(params['tool'],lambda remaining:
                          self.client.call(method,params,timeout=min(timeout,remaining)))

    def tool(self, thread, name, args):
        if isinstance(self.client, AppServer):
            reply = self.call('mcpServer/tool/call',{'threadId':thread,'server':'codex_apps',
                              'tool':name,'arguments':args},timeout=12)
        else:
            reply = self._read(name,lambda remaining:self.client.tool(thread,name,args))
        if reply.get('isError'):
            raise RuntimeError('Unverified source read.')
        return reply


def bounded(items, worker, width, ceiling, deadline):
    """Submit only immediately available work. Return unstarted items to the caller."""
    pending = iter(items)
    running = {}
    with ThreadPoolExecutor(max_workers=ceiling) as pool:
        while True:
            capacity = min(ceiling, width()) if monotonic()<deadline else 0
            while len(running)<capacity:
                try:
                    item = next(pending)
                except StopIteration:
                    break
                running[pool.submit(worker,item)] = item
            if not running:
                break
            done,_ = wait(running,return_when=FIRST_COMPLETED)
            for task in done:
                yield running.pop(task),task
    for item in pending:
        yield item,None
