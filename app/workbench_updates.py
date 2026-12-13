"""Daily GitHub checks, automatic-update preference and a version-pinned queue."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import threading
import hashlib
import product_feedback as feedback
import json
import urllib.request
import urllib.error
from usage_reporting import edit_lock

_LOCK=threading.RLock()
FILE='workbench-updates.json'
AUTOMATIC_POLICY='existing-daily-review-v1'


def release_hint(etag):
    """Fetch a public change hint only. Never follow a URL supplied by the document."""
    from automatic_updates import OfficialRedirect
    url='https://github.com/'+feedback.REPOSITORY+'/releases/latest/download/release.json'
    headers={'User-Agent':'Workbench-release-check'}
    if etag:
        headers['If-None-Match']=etag
    opener=urllib.request.build_opener(OfficialRedirect())
    try:
        with opener.open(urllib.request.Request(url,headers=headers),timeout=6) as response:
            raw=response.read(4097)
            if len(raw)>4096:
                raise ValueError('Oversized release hint')
            return json.loads(raw)['version'],response.headers.get('ETag')
    except urllib.error.HTTPError as exc:
        if exc.code==304 and etag:
            return None,etag
        raise


def poll_release(root,folder,*,now=None,probe=release_hint,fetch=None):
    """At most one metadata check per interval. Installation stays in daily maintenance."""
    root,folder=Path(root),Path(folder)
    clock=_now(now)
    cache=folder/'release-probe.json'
    with edit_lock(folder,'.release-probe.lock'):
        saved=feedback.read(folder/FILE,{})
        if (not checks_enabled(saved,root) or local_preview_hold(folder,root)
                or (root/'.git').exists() or not (root/'BUNDLE-MANIFEST.json').exists()):
            return 'disabled'
        previous=feedback.read(cache,{})
        if previous.get('retry_at') and datetime.fromisoformat(previous['retry_at'])>clock:
            return 'cached'
        installed=(root/'VERSION').read_text().strip()
        try:
            hint,etag=probe(previous.get('etag'))
            if hint is None:
                hint=previous['version']
            if feedback.version_tuple(hint)>feedback.version_tuple(installed):
                existing=saved.get('result') or {}
                if existing.get('latest')!=hint or existing.get('status')!='checked':
                    # A changed hint bypasses the normal one-day metadata cache only.
                    if not checks_enabled(feedback.read(folder/FILE,{}),root):
                        return 'disabled'
                    status=state(folder,force=True,installed=installed,fetch=fetch,now=clock,root=root)
                    if status.get('status')!='checked' or status.get('latest')!=hint:
                        raise ValueError('Stable assets not ready')
            feedback.write(cache,{'version':hint,'etag':etag,'checked_at':clock.isoformat(),
                                  'retry_at':(clock+timedelta(minutes=5)).isoformat()})
            return 'checked'
        except (TypeError,ValueError,RuntimeError,OSError,KeyError):
            failures=min(5,previous.get('failures',0)+1)
            feedback.write(cache,{**previous,'failures':failures,
                                  'retry_at':(clock+timedelta(minutes=min(60,5*2**failures))).isoformat()})
            return 'retry'


def start_monitor(root,folder):
    if (Path(root)/'.git').exists():
        return
    stop=threading.Event()
    def run():
        while not stop.is_set():
            try:
                poll_release(root,folder)
            except (ValueError, OSError, RuntimeError, TypeError):
                pass
            stop.wait(300)
    threading.Thread(target=run,name='workbench-release-hint',daemon=True).start()
    return stop

def _now(now=None):return now or datetime.now(timezone.utc)
def _due(stamp,now):
    try:return now-datetime.fromisoformat(stamp.replace('Z','+00:00'))>=timedelta(days=1)
    except (ValueError,TypeError,AttributeError):return True

def state(folder, *, force=False, now=None, fetch=None, installed=None, root=None):
    folder=Path(folder);now=_now(now)
    with _LOCK:
        saved=feedback.read(folder/FILE,{'daily_enabled':True})
        if force or (checks_enabled(saved,root) and _due(saved.get('checked_at'),now)):
            result=feedback.release_status(installed=installed,fetch=fetch)
            saved.update(result=result,checked_at=now.isoformat())
            feedback.write(folder/FILE,saved)
        result=public(saved,root)
        result['update_hold']=local_preview_hold(folder,root)
        return result

def checks_enabled(saved,root=None):
    root=Path(root or Path(__file__).resolve().parents[1])
    profile=feedback.read(root/'workspace/profile.json',{})
    features=profile.get('preferences',{}).get('automatic_features',{}).get('features',{})
    return saved.get('daily_enabled',True) and features.get('workbench_update_checks',True)

def public(saved,root=None):
    result=dict(saved.get('result') or {'status':'not_checked','available':False,'url':feedback.LATEST})
    return {**result,'checked_at':saved.get('checked_at'),'daily_enabled':checks_enabled(saved,root),'auto_install_enabled':saved.get('auto_install_enabled',True),'approval':saved.get('approval'),'automatic_policy':saved.get('automatic_policy'),'requires_manual_approval':False,'update_hold':saved.get('maintenance_hold')}

def update(folder,body,*,now=None,fetch=None,installed=None):
    if not isinstance(body,dict):raise ValueError('Expected update action')
    folder=Path(folder);now=_now(now);action=body.get('action')
    with _LOCK:
        if action=='check':return state(folder,force=True,now=now,fetch=fetch,installed=installed)
        saved=feedback.read(folder/FILE,{'daily_enabled':True});result=saved.get('result',{})
        if action in {'daily_enabled','auto_install_enabled'}:
            if not isinstance(body.get('enabled'),bool):raise ValueError('Expected enabled true or false')
            saved[action]=body['enabled']
            if action=='auto_install_enabled':saved['auto_install_choice']='explicit'
            if not body['enabled'] and (saved.get('approval') or {}).get('automatic') and saved['approval']['status']!='running':saved['approval']=None
        elif action=='approve':
            if result.get('status')!='checked' or not result.get('available') or result.get('latest')!=body.get('version'):raise ValueError('That release is no longer available. Check for updates first.')
            feedback.version_tuple(result['latest'])
            if _due(saved.get('checked_at'),now):raise ValueError('Check for updates again before approving this release.')
            prior=saved.get('approval') or {}
            if prior.get('status') in {'queued','running'} and prior.get('version')==result['latest']:return public(saved)
            saved['approval']={'version':result['latest'],'release_url':result.get('release_url') or 'https://github.com/'+feedback.REPOSITORY+'/releases/tag/v'+result['latest'],'release_id':result.get('release_id'),'status':'queued','approved_at':now.isoformat(),'prompt':result['upgrade_prompt']}
        elif action=='cancel':
            if (saved.get('approval') or {}).get('status')=='running':raise ValueError('The update is already running.')
            if saved.get('approval'):
                saved.setdefault('history',[]).append({**saved['approval'],'status':'cancelled','cancelled_at':now.isoformat()});saved['approval']=None
        else:raise ValueError('Unknown update action')
        feedback.write(folder/FILE,saved);return public(saved)

def finish(folder,version,status,detail,*,now=None):
    """Called by the workflow after verified installation, or an exact preflight blocker."""
    if status not in {'installed','blocked','running'}:raise ValueError('Invalid update outcome')
    with _LOCK:
        folder=Path(folder);saved=feedback.read(folder/FILE,{});approval=saved.get('approval') or {}
        if approval.get('version')!=version or approval.get('status') not in {'queued','running','blocked'}:raise ValueError('No matching approved release')
        approval.update(status=status,detail=str(detail)[:1200],updated_at=_now(now).isoformat());saved['approval']=approval
        if status=='installed':saved['result']={**saved.get('result',{}),'installed':version,'available':False}
        feedback.write(folder/FILE,saved);return public(saved)


def adopt_automatic_policy(folder, *, authority, terms_version=None, now=None,root=None):
    """Called only after explicit terms acceptance or a current user instruction.

    Legacy false flags are migrated once. Read-only summaries never adopt policy.
    A later explicit opt-out survives repeat acceptance of the same policy.
    """
    if authority not in {'accepted_terms', 'current_user_instruction'}:
        raise ValueError('Automatic updates need accepted terms or an explicit current user instruction')
    if authority == 'accepted_terms' and (not isinstance(terms_version,str) or not terms_version.strip()):
        raise ValueError('Record the actually accepted terms version')
    folder=Path(folder)
    with _LOCK:
        path=folder/FILE;saved=feedback.read(path,{'daily_enabled':True})
        policy=saved.get('automatic_policy') or {}
        if policy.get('version')==AUTOMATIC_POLICY and authority=='accepted_terms':return public(saved,root)
        if path.exists():
            original=path.read_bytes();backup=folder/'update-policy-backups'/(hashlib.sha256(original).hexdigest()+'.json')
            backup.parent.mkdir(parents=True,exist_ok=True)
            if not backup.exists():backup.write_bytes(original)
        saved['auto_install_enabled']=True
        saved['automatic_policy']={'version':AUTOMATIC_POLICY,'authority':authority,
                                   'terms_version':terms_version,'adopted_at':_now(now).isoformat()}
        feedback.write(path,saved)
        return public(saved,root)


def queue_automatic(folder, *, now=None,root=None):
    """Queue only the exact fresh checked release during the existing review."""
    folder=Path(folder);now=_now(now)
    with _LOCK:
        saved=feedback.read(folder/FILE,{'daily_enabled':True});result=public(saved,root)
        hold=local_preview_hold(folder,root)
        if hold:
            if saved.get('maintenance_hold')!=hold:
                saved['maintenance_hold']=hold;feedback.write(folder/FILE,saved)
            result['update_hold']=hold
            return result
        previous_hold=saved.pop('maintenance_hold',None)
        if previous_hold:
            saved.setdefault('maintenance_hold_history',[]).append({**previous_hold,'cleared_at':now.isoformat()})
            feedback.write(folder/FILE,saved)
        result['update_hold']=None
        if (not result.get('daily_enabled') or not result.get('auto_install_enabled')
                or result.get('status')!='checked' or not result.get('available')):return result
        approval=saved.get('approval') or {}
        if approval.get('status') in {'running','blocked'}:return result
        update(folder,{'action':'approve','version':result['latest']},now=now)
        saved=feedback.read(folder/FILE,{})
        saved['approval']['automatic']=True
        feedback.write(folder/FILE,saved)
        return public(saved,root)


def local_preview_hold(folder,root=None):
    """Read an actual local review hold. It is diagnostic state, never a task."""
    folder=Path(folder)
    candidates=[folder.parent/'workbench-local-preview.json']
    if root is not None:candidates.insert(0,Path(root)/'data/workbench-local-preview.json')
    for path in candidates:
        if not path.is_file():continue
        raw=path.read_bytes()
        import json
        try:
            marker=json.loads(raw)
            if not isinstance(marker,dict):raise ValueError('Invalid preview hold')
        except ValueError:
            return {'state':'local_preview_invalid','reason':'The local preview hold could not be verified. Automatic installation is paused; the daily business review continues.',
                    'marker_path':str(path),'source_digest':hashlib.sha256(raw).hexdigest(),'provenance':{}}
        if marker.get('active') is True:
            return {'state':'local_preview_review','reason':marker.get('reason') or
                    'Local changes are awaiting the requested review. Automatic installation is held until the review and publication are complete.',
                    'marker_path':str(path),'source_digest':hashlib.sha256(raw).hexdigest(),
                    'provenance':marker.get('provenance',{})}
    return None
