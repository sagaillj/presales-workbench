"""Body-free review health. Timers never grant access or renew usage leases."""
import json
from pathlib import Path
import sqlite3
import re
import subprocess
import sys
import time

import review_budget as budget
from usage_reporting import edit_lock, save

FALLBACK = {'state':'unavailable','lanes':[],'actions':[]}
REMEDIES = {'sign_in':'Sign back in', 'permission':'Check access'}
NAMES = {'slack':'Slack', 'gmail':'Gmail', 'calendar':'Calendar', 'drive':'Drive',
         'hubspot':'HubSpot', 'wispr':'Wispr', 'hex':'Hex', 'assignments':'Assignments',
         'calls':'Calls','final-slack':'Final Slack check','final-gmail':'Final Gmail check',
         'closeout':'Closeout'}


def plan(trace, at):
    """Classify each unresolved leaf. A successful retry settles only its ancestor."""
    started=trace['deadline_epoch']-budget.RUN_LIMIT
    running=trace['state']=='running' and at<trace['deadline_epoch']
    active=running and at-started>=budget.TARGET
    result={'run':trace['run'],'state':trace['state'],'started_at':trace['started_at'],
            'elapsed_seconds':trace['elapsed_seconds'],'auditing':active,
            'actions':[], 'lanes':[], 'retry':[], 'open':0}
    lanes={}
    depth={}
    for row in trace['reads']:
        name=row['lane']
        if name not in NAMES:
            continue
        lane=lanes.setdefault(name,{'name':NAMES[name],'lane':name,'first':row['started'],
            'verified_at':None,'issues':0,'active':0,'recovered':0,'reasons':[]})
        depth[row['id']]=depth.get(row.get('retry_of'),-1)+1
        if row.get('retried_by'):
            continue
        if row['state']=='completed' and row.get('finished') is not None:
            lane['verified_at']=max(lane['verified_at'] or 0,row['finished'])
            lane['recovered']+=int(depth[row['id']]>0)
            continue
        if row['state']=='running' and running and row['deadline']>at:
            result['open']+=1
            lane['active']+=1
            continue
        reason=row.get('reason') or ('timeout' if row['state']=='timed_out' else 'unverified')
        lane['issues']+=1
        if reason not in lane['reasons']:
            lane['reasons'].append(reason)
        if reason in REMEDIES:
            action={'source':NAMES[name],'remedy':REMEDIES[reason]}
            if action not in result['actions']:
                result['actions'].append(action)
        if reason in budget.RETRYABLE and depth[row['id']]<budget.MAX_RETRIES:
            cutoff=min(lane['first']+budget.LANE_LIMIT,trace['deadline_epoch']-
                       (0 if name in budget.FINAL_LANES else budget.CLOSEOUT_RESERVE))
            due=max(row.get('next_at') or at,at)
            if running and due<cutoff:
                result['retry'].append({'lane':name,'ticket':row['id'],'kind':row['kind'],
                                        'wait_seconds':round(due-at,2)})
            if not running and (row.get('next_at') or 0)<=at:
                lane.setdefault('tickets',[]).append(row['id'])
    for lane in lanes.values():
        issues=lane.pop('reasons')
        lane.pop('first')
        lane['retryable']=bool(not running and lane.get('tickets') and
                               len(lane['tickets'])==lane['issues'] and not lane['active'])
        if not lane['retryable']:
            lane.pop('tickets',None)
        lane['state']=('needs_user' if any(r in REMEDIES for r in issues) else
                       'gap' if issues else 'reading' if lane['active'] else 'checked')
        if lane['state']=='needs_user':
            result['retry']=[item for item in result['retry'] if item['lane']!=lane['lane']]
        result['lanes'].append(lane)
    result['phase']=('closed' if not running else 'closeout' if at>=started+budget.NORMAL_INTAKE
                     else 'recover' if active else 'normal')
    return result


def retry_scope(last, run):
    if (not run or run!=last.get('run') or
            last['state'] not in ('partial','failed','timed_out','usage_lease_expired','deadline_expired')):
        return {}
    return {row['lane']:row['tickets'] for row in last['lanes'] if row.get('retryable') and row.get('tickets')}


def health(folder, now=None):
    at=time.time() if now is None else now
    try:
        trace=budget.latest(folder,now=at)
        return plan(trace,at) if trace else {**FALLBACK,'state':'empty'}
    except (sqlite3.Error,OSError,TypeError,ValueError,KeyError):
        return FALLBACK.copy()


def inspect_run(folder,run,now=None):
    at=time.time() if now is None else now
    trace=budget.receipt(folder,'audit',run,now=at)
    summary=plan(trace,at)
    if summary['elapsed_seconds']>=budget.TARGET:
        save(Path(folder)/'review-audits'/(run+'.json'),summary)
    return summary


def steer(folder,run,minutes):
    """Bounded private reminder to the coordinator already working on this turn."""
    try:
        report=inspect_run(folder,run)
    except (OSError,sqlite3.Error,ValueError,TypeError):
        report=None
    if report and report['state'] not in ('running','usage_lease_expired'):
        return None
    if not report or report['state']=='usage_lease_expired':
        return ('The review clock or usage lease is unavailable. Reconcile ownership and save verified progress. '
                'Do not start another run, replay effects or claim missing coverage. Finish with the actual gaps.')
    compact={key:report[key] for key in ('phase','actions','retry','open')}
    return ('Workbench automatic audit at minute '+str(minutes)+'. '+json.dumps(compact,separators=(',',':'))+
            ' Check ongoing reads first. Recover only outstanding authorized read-only tickets with their exact '
            'original scope and remaining deadline. Do not repeat completed work, writes or sends. '
            'Close blocked sources now. Give only actionable sign-in or permission instructions to the user. '
            'Save the verified results and close partial for any unresolved work. '+
            ('Stop intake and finish the final deltas now.' if minutes>=27 else 'Drop optional work.'))


def launch(folder,run):
    """Monitor real daily jobs independently of an open browser and of model progress."""
    subprocess.Popen([sys.executable,str(Path(__file__).resolve()),str(Path(folder).resolve()),run],
                     stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                     start_new_session=True)


def watch(folder,run,*,clock=time.time,sleep=time.sleep):
    # A separate local process owns no credentials, model client or network requests.
    with edit_lock(folder,'.review-audit-'+run+'.lock'):
        while True:
            now=clock()
            status=budget.receipt(folder,'status',run,now=now)
            if status['state'] not in ('running','deadline_expired','usage_lease_expired'):
                return
            if status['elapsed_seconds']>=budget.TARGET or status['state']!='running':
                summary=inspect_run(folder,run,now)
                if summary['state']!='running':
                    return
            next_check=min(status['deadline_epoch'],now+60)
            if status['elapsed_seconds']<budget.TARGET:
                next_check=min(next_check,status['deadline_epoch']-budget.RUN_LIMIT+budget.TARGET)
            sleep(max(.05,next_check-now))


if __name__=='__main__':
    if len(sys.argv)==3 and re.fullmatch(r'[A-Za-z0-9_-]{1,140}',sys.argv[2]):
        try:
            watch(Path(sys.argv[1]),sys.argv[2])
        except (OSError,ValueError,sqlite3.Error):
            pass
