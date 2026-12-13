"""Local polls only. Account access and recurring consent stay installation-specific."""
from datetime import datetime, timezone
from threading import Event, Thread
import sqlite3
from zoneinfo import ZoneInfo
import automation_preferences
import crm_delta
import orientation
import workbench_edition
from manager_policy import source_enabled
from manual_review import daily_job_ids, active_daily
from usage_reporting import read, save


def allowed(profile, email):
    owner=(profile.get('identity',{}).get('email') or '').casefold()
    if (not owner or owner!=email or not orientation.local_polling(profile)['enabled']
            or workbench_edition.public(profile.get('edition'),owner)['edition']!='ic'):
        return set()
    flags=automation_preferences.state(profile)['features']
    return {source for source,key in (('gmail','email'),('slack','slack'),('calendar','calendar'))
            if source_enabled(profile,key) and (key=='calendar' or flags[key+'_action_capture'] is True)}


def start_ic(root,folder,profile):
    from hourly_review import HourlyReview
    initial=profile()
    owner=(initial.get('identity',{}).get('email') or '').casefold()
    if not owner or workbench_edition.public(initial.get('edition'),owner)['edition']!='ic':
        return

    def preferences():
        current=profile()
        schedule=orientation.local_polling(current)
        worker.daily_ids=daily_job_ids(current)
        features=automation_preferences.state(current)['features']
        return {**schedule,'enabled':bool(allowed(current,owner)),
                'weekly_qci_reviews':(features['weekly_qci_reviews'] is True and
                        current.get('preferences',{}).get('modules',{}).get('weekly_qci',True) is True)}

    worker=HourlyReview(root,folder,owner,preference_source=preferences,
                        authorized_sources=lambda: allowed(profile(),owner))
    worker.start()
    return worker


def start_crm(root,folder,profile):
    stop=Event()
    def loop():
        while not stop.is_set():
            now=datetime.now(timezone.utc)
            delay=300
            try:
                current=profile()
                cfg=orientation.local_polling(current)
                if cfg['enabled'] and source_enabled(current,'crm'):
                    local=now.astimezone(ZoneInfo(cfg['timezone']))
                    # Let assignment membership refresh before reading the corresponding activities.
                    slot=local.replace(minute=0,second=0,microsecond=0)
                    if (local.weekday()<5 and slot.strftime('%H:%M') in cfg['times']
                            and not active_daily(folder,daily_job_ids(current))):
                        def authorized():
                            return profile()==current and not active_daily(folder,daily_job_ids(current))
                        status=crm_delta.poll(root,folder,current,now,authorized)
                        if status:
                            save(folder/'crm-poll-latest.json',{**status,'observed_at':now.isoformat()})
                        next_check=now.timestamp()+3600-local.minute*60-local.second
                        if status and status.get('retry_after'):
                            next_check=min(next_check,datetime.fromisoformat(status['retry_after']).timestamp())
                        delay=max(1,next_check-datetime.now(timezone.utc).timestamp())
            except (OSError,ValueError,TypeError,KeyError,RuntimeError,AttributeError,sqlite3.Error):
                try:
                    save(folder/'crm-poll-latest.json',{'state':'partial','observed_at':now.isoformat(),
                         'gap':'CRM change inventory incomplete. Reconcile from the last verified window.'})
                except OSError:
                    pass
            stop.wait(delay)
    Thread(target=loop,daemon=True,name='workbench-crm-poll').start()
    return stop
