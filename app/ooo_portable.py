"""Run a planner for the verified account that owns this installation."""
from datetime import datetime, timedelta
from pathlib import Path
import re
from threading import Lock, Thread
from time import monotonic
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import ooo
from dfy_runner import profile_matches
from manager_sources import calendar_events, native
from ooo_browser_runner import Worker
from ooo_connections import WorkConnections, start_worker
from usage_reporting import read


def settings(profile, folder):
    identity = profile.get('identity', {})
    email = str(identity.get('email') or '').strip().lower()
    if identity.get('verified') is not True or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        return None
    org = profile.get('organization', {})
    verified = read(Path(folder)/'ooo-connections.json', {})
    if verified.get('verified') is not True or verified.get('email') != email:
        verified = {}
    zone = verified.get('timezone') or org.get('timezone') or 'UTC'
    try:
        ZoneInfo(zone)
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        zone = 'UTC'
    edition = profile.get('edition', {})
    slack_id = edition.get('slack_id') if edition.get('verified') is True and edition.get('email') == email else None
    shared = verified.get('shared_calendar_id') if all(verified.get(k) for k in ('shared_calendar', 'segment', 'team')) else None
    return {'email':email, 'timezone':zone, 'name':identity.get('name') or email,
            'manager':verified.get('manager') or '', 'manager_slack_id':verified.get('manager_slack_id'),
            'shared_calendar_id':shared, 'shared_calendar':verified.get('shared_calendar') if shared else '',
            'segment':verified.get('segment') or '', 'team':verified.get('team') or '',
            'slack_id':slack_id, 'native_slack_status':bool(slack_id),
            'holiday_country':verified.get('holiday_country') or org.get('country'),
            'holiday_province':verified.get('holiday_province')}


class Planner:
    def __init__(self, root, folder, account_settings):
        self.root = root
        self.folder = folder/'out-of-office-accounts'/ooo.digest(account_settings['email'])
        self.settings = account_settings
        self.connection = WorkConnections(root,account_settings)
        self.browser = Worker(root,self.folder,lambda _:self.settings)
        self.browser.start()
        start_worker(root,self.folder,lambda _:self.settings)
        self.lock = Lock()
        self.import_running = False
        self.last_import = None
        self.import_status = None

    def import_existing(self):
        status = 'unavailable'
        try:
            zone = ZoneInfo(self.settings['timezone'])
            now = datetime.now(zone)
            start = (now-timedelta(days=30)).replace(hour=0,minute=0,second=0,microsecond=0)
            end = start+timedelta(days=120)
            with self.connection._thread() as (client,thread):
                account = client.tool(thread,'google_calendar.get_profile',{})
                if not profile_matches(account,self.settings['email']):
                    return
                deadline = monotonic()+20
                def call(tool,args):
                    return native(client,thread,tool,args,deadline)
                primary,verified = calendar_events(call,'primary',start,end)
                status = 'complete' if verified else 'partial' if primary else 'unavailable'
                shared = []
                shared_id = self.settings.get('shared_calendar_id')
                shared_checked = True
                if shared_id:
                    shared,shared_checked = calendar_events(call,shared_id,start,end)
                    if not shared_checked:
                        shared = []
                        status = 'partial' if primary else status
                if primary:
                    ooo.import_calendar(self.folder,self.settings,primary,shared,shared_complete=shared_checked)
                import ooo_coverage
                ooo_coverage.observe(self.folder.parent.parent,self.settings['email'],primary,now,
                                     self.settings['timezone'],complete=verified,start=start,end=end)
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, TimeoutError):
            pass
        finally:
            with self.lock:
                self.import_running = False
                self.last_import = monotonic()
                self.import_status = status

    def state(self):
        with self.lock:
            if not self.import_running and (self.last_import is None or monotonic()-self.last_import >= 900):
                self.import_running = True
                Thread(target=self.import_existing,name='workbench-out-of-office-import',daemon=True).start()
        state = ooo.state(self.folder,self.settings,self.connection)
        return {**state,'calendar_import_running':self.import_running,'calendar_import_status':self.import_status}

    def update(self, body):
        if body.get('action') == 'browser_handoff':
            return ooo.browser_handoff(self.folder,self.settings,body,self.connection)
        result = ooo.update(self.folder,self.settings,body,self.connection,queue_browser=True)
        self.browser.trigger()
        return result
