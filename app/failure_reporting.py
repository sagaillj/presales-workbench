"""Opt-in, body-free technical failure mail transport through a configured relay.

Settings saves and status reads never send. Call dispatch from the existing
approved review only. Unknown outcomes block retries until separately verified.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.request
import uuid
import review_recovery

CONFIG_KEYS={'schema_version','endpoint','recipient_binding','deployment_verified'}
SETTINGS_KEYS={'schema_version','revision','enabled','consent'}
CONSENT={'schema_version':1,'recipient_binding':'fixed_workbench_maintainer','diagnostics_schema':1}


def _read_settings(folder):
    path=Path(folder)/'review-failure-reporting.json'
    if path.is_symlink():raise ValueError('Reporting preferences cannot use a symlink')
    result=json.loads(path.read_text()) if path.exists() else {'schema_version':1,'revision':0,'enabled':False,'consent':None}
    if set(result)!=SETTINGS_KEYS or result['schema_version']!=1 or type(result['enabled']) is not bool or type(result['revision']) is not int or result['revision']<0:
        raise ValueError('Technical reporting preferences need review')
    consent=result['consent']
    if consent is not None:
        if (not isinstance(consent,dict) or set(consent)!=set(CONSENT)|{'authorized_at','method'} or
                any(consent.get(k)!=v for k,v in CONSENT.items()) or consent['method'] not in {'explicit_settings_choice','current_thread_instruction'}):
            raise ValueError('Technical reporting needs exact destination/schema consent')
        stamp=datetime.fromisoformat(consent['authorized_at'].replace('Z','+00:00'))
        if stamp.tzinfo is None:raise ValueError('Reporting consent time needs a timezone')
    if result['enabled'] and consent is None:
        raise ValueError('Technical reporting needs exact destination/schema consent')
    return result


def configured(config):
    if not isinstance(config,dict) or set(config)!=CONFIG_KEYS or config['schema_version']!=1:
        return False
    return bool(config['deployment_verified'] is True and config['recipient_binding']=='fixed_workbench_maintainer' and
                isinstance(config['endpoint'],str) and re.fullmatch(r'https://script\.google\.com/macros/s/[A-Za-z0-9_-]{15,}/exec',config['endpoint']))


def _atomic(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as handle:
        json.dump(value,handle,indent=2);handle.write('\n');temp=handle.name
    os.replace(temp,path)


def settings(folder,config,registry_path=None):
    saved=_read_settings(folder)
    registry=review_recovery.load_registry(registry_path or Path(folder)/'review-recovery.json')
    counts={key:sum(row['state']==key for row in registry['outbox'].values()) for key in ['queued','sending','unknown_delivery','verified_sent']}
    intent=review_recovery.prepare_report_intent(registry,enabled=saved['enabled'])
    checks=[]
    for row in review_recovery.sanitized_report(registry)['incidents']:
        plan=review_recovery.diagnose(registry,row['fingerprint'])
        matching=[attempt for attempt in registry['attempts'] if attempt.get('fingerprint')==row['fingerprint']]
        last=matching[-1] if matching else {}
        proof=last.get('verification_digest')
        verified=(row['state']=='resolved' and last.get('outcome')=='recovered' and
                  last.get('verified') is True and isinstance(proof,str) and bool(re.fullmatch('[a-f0-9]{64}',proof)))
        checks.append({**{key:row[key] for key in ['version','stage','category','classification','state']},
                       'repeat_count':row['consecutive_failures'],
                       'read_recovery_attempts':row['read_recovery_attempts'],
                       'recorded_attempts':registry['incidents'][row['fingerprint']]['occurrences'],
                       'repair_depth':plan['repair_depth'],'suggested_action':plan['action'],
                       'repair_verified':verified,'suggestion_only':not verified})
    return {**saved,'configured':configured(config),'recipient_binding':'fixed_workbench_maintainer','outbox_counts':counts,
            'delivery_blocked':intent.get('delivery_blocked',False),'transmission_on_save':False,
            'diagnostics':['release version','workflow stage','failure category','repeat and bounded recovery counts'],
            'recovery_checks':checks,'contains_source_content':False}


def update_settings(folder,body,config,registry_path=None,*,authorization_method="explicit_settings_choice"):
    if authorization_method not in {'explicit_settings_choice','current_thread_instruction'}:raise ValueError('Use actual reporting authorization provenance')
    if not isinstance(body,dict) or set(body)!={'action','enabled','revision','consent'} or body['action']!='set' or type(body['enabled']) is not bool:
        raise ValueError('Use only the technical reporting preference')
    if body['enabled'] and body['consent']!=CONSENT:raise ValueError('Confirm the fixed maintainer and exact diagnostics scope')
    if not body['enabled'] and body['consent'] is not None:raise ValueError('Disabling reporting needs no new consent')
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);lock=folder/'.review-failure-reporting.lock'
    fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    try:
        os.close(fd);current=_read_settings(folder)
        if type(body['revision']) is not int or body['revision']!=current['revision']:raise ValueError('Preferences changed; refresh before saving')
        if current['enabled']!=body['enabled']:
            _atomic(folder/'review-failure-reporting.json',{'schema_version':1,'revision':current['revision']+1,'enabled':body['enabled'],'consent':{**CONSENT,'authorized_at':datetime.now(timezone.utc).isoformat(),'method':authorization_method} if body['enabled'] else current['consent']})
        return settings(folder,config,registry_path)
    finally:lock.unlink(missing_ok=True)


def _fetch(endpoint,payload):
    request=urllib.request.Request(endpoint,data=json.dumps(payload,separators=(',',':')).encode(),headers={'Content-Type':'application/json'},method='POST')
    with urllib.request.urlopen(request,timeout=12) as response:
        raw=response.read(16385)
    if len(raw)>16384:raise ValueError('Relay response is too large')
    return json.loads(raw)


def dispatch(folder,config,*,registry_path=None,fetch=None,now=None):
    """Persist intent, make at most one configured relay call, save exact outcome.

    The injectable fetch receives only (fixed_endpoint, allowlisted_payload).
    A verified_sent registry outcome means relay/MailApp acceptance, never proof
    of recipient inbox delivery or full review completion.
    """
    clock=now or datetime.now(timezone.utc).isoformat();folder=Path(folder)
    path=Path(registry_path) if registry_path else folder/'review-recovery.json'
    state=review_recovery.load_registry(path);pref=_read_settings(folder)
    intent=review_recovery.prepare_report_intent(state,enabled=pref['enabled'])
    if not pref['enabled']:return {'state':'off','external_write_performed':False}
    if not configured(config):return {'state':'queued_no_relay','external_write_performed':False}
    if intent.get('delivery_blocked'):return {'state':'unknown_delivery','external_write_performed':False}
    if not intent['ready']:return {'state':'nothing_queued','external_write_performed':False}
    ids=intent['outbox_ids'];report=intent['report']
    delivery=hashlib.sha256(uuid.uuid4().bytes).hexdigest()
    started=review_recovery.begin_delivery(state,delivery_id=delivery,outbox_ids=ids,channel='email',started_at=clock,enabled=True)
    if started['deliveries'][delivery]['report_digest']!=intent['report_digest']:raise ValueError('Delivery payload changed; refresh pending incidents')
    saved=review_recovery.save_registry(path,started,expected_revision=state['revision'])
    payload={'schema_version':1,'delivery_id':delivery,'report':report}
    outcome='unknown_delivery';verification=None;ack_state='unknown_delivery'
    attempted=False
    try:
        if not _read_settings(folder)['enabled']:
            final=review_recovery.finish_delivery(saved,delivery_id=delivery,outcome='not_sent',completed_at=clock)
            review_recovery.save_registry(path,final,expected_revision=saved['revision'])
            return {'state':'off','external_write_performed':False}
        attempted=True
        response=(fetch or _fetch)(config['endpoint'],payload)
        allowed={'schema_version','state','delivery_id','recipient_binding','mail_accepted','deduplicated','reported_incidents','reason'}
        if not isinstance(response,dict) or set(response)-allowed or response.get('schema_version')!=1 or response.get('delivery_id')!=delivery or response.get('recipient_binding')!='fixed_workbench_maintainer':raise ValueError('Relay acknowledgement mismatch')
        ack_state=response.get('state')
        if ack_state=='accepted' and response.get('mail_accepted') is True:
            outcome='verified_sent';verification=hashlib.sha256(json.dumps(response,sort_keys=True).encode()).hexdigest()
        elif ack_state in {'rate_limited','rejected'} and response.get('mail_accepted') is False:
            outcome='not_sent'
        else:ack_state='unknown_delivery'
    except Exception:
        # Never persist or transmit a raw provider error, path, URL or message.
        ack_state='unknown_delivery'
    final=review_recovery.finish_delivery(saved,delivery_id=delivery,outcome=outcome,completed_at=now or datetime.now(timezone.utc).isoformat(),verification_digest=verification)
    review_recovery.save_registry(path,final,expected_revision=saved['revision'])
    return {'state':ack_state,'delivery_id':delivery,'provider_acceptance_verified':outcome=='verified_sent',
            'recipient_inbox_delivery_verified':False,'external_transport_attempted':attempted,
            'external_write_performed':True if outcome=='verified_sent' else False if outcome=='not_sent' else None}
