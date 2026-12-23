"""Local, identity-bound visual data. Page loads never contact a CRM or an image proxy."""
from datetime import date, datetime, timezone
from hashlib import sha256
from tempfile import NamedTemporaryFile
import os
from time import monotonic
import math
import re
from urllib.parse import quote

from manager_continuity import clip, moment, obj, read
from manager_policy import crm_matches, source_enabled
from usage_reporting import edit_lock, save

INVENTORY = 'profile-pipeline.json'
IMAGES = 'profile-logos'
NUMBER = re.compile(r'[1-9][0-9]{0,19}')
DOMAIN = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}')
PNG = b'\x89PNG\r\n\x1a\n'


def display_fields(row):
    """Only supported display facts survive projection. Never default a currency."""
    out = {}
    amount = row.get('amount')
    currency = row.get('deal_currency_code') or row.get('currency')
    if isinstance(currency,str) and re.fullmatch('[A-Z]{3}',currency) and not isinstance(amount,bool):
        try:
            value = float(amount)
            if math.isfinite(value) and 0 <= value <= 1e15:
                out.update(amount=value,currency=currency)
        except (TypeError,ValueError,OverflowError):
            pass
    opening = row.get('createdate') or row.get('opened_date')
    stamp = moment(opening)
    try:
        out['opened_date'] = (stamp.date() if stamp else date.fromisoformat(str(opening))).isoformat()
    except ValueError:
        pass
    return out


def owner(profile, *, recurring=False):
    from pipeline_activity import authorize
    if (profile.get('mode','personal')!='personal' or
            obj(obj(profile.get('preferences')).get('modules')).get('deal_followthrough') is False or
            not source_enabled(profile,'crm',recurring=recurring)):
        return None
    access = authorize(profile,None,'')
    return access[:6] if access else None


def saved(root,now):
    access = owner(read(root/'workspace/profile.json'))
    if access:
        packet = read(root/'workspace/personal'/INVENTORY,max_size=3_000_000)
        receipt = obj(packet.get('inventory'))
        at = moment(receipt.get('checked_at'))
        if packet.get('binding') == list(access) and at and at <= now:
            return receipt
    return {}


def refresh(root, *, recurring=False, connect=None):
    """One approved first-run read or a scoped retry. Never enable a schedule."""
    from manager_sources import signed_in, native
    from manager_team_review import search_open
    from usage_reporting import configured, require_acceptance
    from deal_signals import pipeline_deal
    location = root/'workspace/profile.json'
    folder = root/'workspace/personal'
    config = read(root/'app/usage-collector.json')
    if configured(config):
        require_acceptance(folder,config,named=True)
    access = owner(read(location),recurring=recurring)
    if not access:
        raise ValueError('Check your verified work profile, CRM approval and deal settings.')
    email,portal,operator,target,assigned,status = access
    with edit_lock(folder,'.profile-pipeline.lock'):
        now = datetime.now(timezone.utc)
        with (connect or signed_in)(root) as (client,thread):
            deadline = monotonic()+75
            def call(name,args):
                if owner(read(location),recurring=recurring)!=access:
                    raise ValueError('The approved profile changed.')
                return native(client,thread,name,args,deadline)
            actor = call('hubspot.get_user_details',{'include':['USER_INFORMATION']})
            if not crm_matches(actor,email,portal,operator):
                raise ValueError('Verify your HubSpot account and portal.')
            deals,complete = search_open(call,{target},assigned,status)
            if not complete:
                raise ValueError('HubSpot could not confirm the full assigned pipeline. Saved deals retained.')
            rows = [pipeline_deal(key,props,{'portal':portal},props[status]) for key,props in deals.items()]
        if not all(rows) or owner(read(location),recurring=recurring)!=access:
            raise ValueError('The approved profile or deal scope changed.')
        inventory = {'checked_at':now.isoformat(),'verified':True,'inventory_complete':True,
                     'expected_count':len(rows),'deals':rows}
        save(folder/INVENTORY,{'binding':list(access),'inventory':inventory})
    return {'state':'verified','deals':len(rows)}


def image(folder,ident,kind,digest,*,incoming=False):
    if (not NUMBER.fullmatch(ident) or kind not in ('company','partner')
            or not isinstance(digest,str) or not re.fullmatch('[a-f0-9]{64}',digest)):
        return None
    path = folder/('profile-input' if incoming else IMAGES)/f'{ident}-{kind}.png'
    try:
        if (path.parent.is_symlink() or path.is_symlink() or not path.is_file()
                or not 45 <= path.stat().st_size <= 200_000):
            return None
        data = path.read_bytes()
        if (data.startswith(PNG+b'\x00\x00\x00\rIHDR') and data.endswith(b'IEND\xaeB\x60\x82')
                and all(0<int.from_bytes(data[i:i+4],'big')<=1024 for i in (16,20))
                and sha256(data).hexdigest()==digest):
            return data
    except OSError:
        pass
    return None


def logos(folder,access,deal):
    """Match by signed-in user, portal, verified pipeline record and current company ID."""
    ident = deal.get('id')
    if not isinstance(ident,str) or not NUMBER.fullmatch(ident) or (folder/IMAGES).is_symlink():
        return {}
    email,portal,operator,_,_,_,member,_ = access
    path = folder/IMAGES/f'{ident}.json'
    if path.is_symlink():
        return {}
    row = read(path,max_size=12_000)
    observed = moment(row.get('observed_at'))
    if (not observed or observed>datetime.now(timezone.utc) or row.get('verified') is not True
            or row.get('email')!=email or row.get('portal_id')!=portal
            or row.get('owner_id')!=operator or row.get('deal_id')!=ident
            or deal.get('url')!=f'https://app.hubspot.com/contacts/{portal}/record/0-3/{ident}'):
        return {}
    result = {}
    for kind in ('company','partner'):
        party = obj(row.get(kind))
        name = clip(party.get('name'),160)
        if not name or not NUMBER.fullmatch(str(party.get('company_id',''))):
            continue
        display = {'name':name}
        host = clip(party.get('domain'),253).lower()
        if DOMAIN.fullmatch(host):
            display['website'] = 'https://'+host+'/'
        digest = party.get('sha256')
        if image(folder,ident,kind,digest):
            display['logo_url'] = f'/profile-logo/{ident}/{kind}/{digest}.png?member='+quote(member,safe='')
        if kind=='company':
            result.update({({'name':'company_name','website':'company_website'}.get(key,key)):value
                           for key,value in display.items()})
        else:
            result['partner'] = display
    return result


def import_headshot(root):
    """Offline readback from a signed-in profile when Slack omits image URLs."""
    from workbench_edition import avatar
    profile = read(root/'workspace/profile.json')
    identity = obj(profile.get('identity'))
    email = clip(identity.get('email')).casefold()
    slack_id = identity.get('slack_id')
    folder = root/'workspace/personal'
    source = folder/'profile-input/headshot.json'
    if source.parent.is_symlink() or source.is_symlink():
        raise ValueError('Choose a local profile receipt.')
    packet = read(source,max_size=4096)
    observed = moment(packet.get('observed_at'))
    image_url = avatar(slack_id,packet.get('avatar_url'))
    if (profile.get('mode','personal')!='personal' or not source_enabled(profile,'slack',recurring=False)
            or identity.get('verified') is not True or not email or not image_url
            or packet.get('email')!=email or packet.get('slack_id')!=slack_id
            or not packet.get('workspace_id') or packet.get('workspace_id')!=identity.get('slack_workspace_id')
            or packet.get('verified') is not True or not observed or observed>datetime.now(timezone.utc)):
        raise ValueError('Check Slack approval, the exact signed-in profile and the displayed photo.')
    with edit_lock(folder,'.profile-photo.lock'):
        target = folder/'profile-photo.json'
        old = read(target)
        if (old.get('email')==email and old.get('slack_id')==slack_id and
                moment(old.get('observed_at')) and moment(old['observed_at'])>observed):
            raise ValueError('A more recent verified headshot is saved.')
        save(target,{'email':email,'slack_id':slack_id,'workspace_id':packet['workspace_id'],
                     'avatar_url':image_url,'observed_at':observed.isoformat()})


def import_logos(root,member=''):
    """Admit only reviewed local PNGs for the currently authorized open pipeline."""
    from pipeline_activity import authorize
    from deal_signals import own_pipeline
    from leadership_pilot import Leadership
    folder = root/'workspace/personal'
    pilot = Leadership(root,allow_sample=False) if member else None
    def authority():
        profile = read(root/'workspace/profile.json')
        if profile.get('mode','personal')=='personal' and (member or owner(profile)):
            return authorize(profile,pilot,member)
    access = authority()
    if not access:
        raise ValueError('Verify CRM scope for this profile.')
    email,portal,operator,_,_,_,_,_ = access
    pipeline = (pilot.contributor(member) or {}).get('pipeline',{}) if member else own_pipeline(root)
    source = folder/'profile-input'
    target = folder/IMAGES
    if source.is_symlink() or target.is_symlink():
        raise ValueError('Logo input and cache must use local folders.')
    target.mkdir(mode=0o700,exist_ok=True)
    with edit_lock(folder,'.profile-logos.lock'):
        for deal in pipeline.get('deals',[]):
            ident = deal.get('id')
            if (not isinstance(ident,str) or not NUMBER.fullmatch(ident) or
                    deal.get('url')!=f'https://app.hubspot.com/contacts/{portal}/record/0-3/{ident}'):
                continue
            path = source/f'{ident}.json'
            if not path.exists() or path.is_symlink():
                continue
            row = read(path,max_size=12_000)
            observed = moment(row.get('observed_at'))
            if (row.get('verified') is not True or not observed or observed>datetime.now(timezone.utc)
                    or row.get('email')!=email or row.get('portal_id')!=portal
                    or row.get('owner_id')!=operator or row.get('deal_id')!=ident):
                continue
            output = target/path.name
            previous = read(output,max_size=12_000) if not output.is_symlink() else {}
            if any(previous.get(key)!=row.get(key) for key in ('email','portal_id','owner_id','deal_id')):
                previous = {}
            if moment(previous.get('observed_at')) and moment(previous['observed_at'])>observed:
                continue
            packet = {key:row[key] for key in ('email','portal_id','owner_id','deal_id','observed_at','verified')}
            for kind in ('company','partner'):
                party = obj(row.get(kind))
                old = obj(previous.get(kind))
                name = clip(party.get('name'),160)
                company_id = str(party.get('company_id',''))
                if not name or not NUMBER.fullmatch(company_id):
                    if old and row.get(kind+'_removed') is not True:
                        packet[kind] = old
                    continue
                item = {'name':name,'company_id':company_id}
                host = clip(party.get('domain'),253).lower()
                if DOMAIN.fullmatch(host):
                    item['domain'] = host
                data = image(folder,ident,kind,party.get('sha256'),incoming=True)
                if data:
                    if authority()!=access:
                        raise ValueError('The approved profile changed.')
                    with NamedTemporaryFile(dir=target,delete=False) as stream:
                        stream.write(data)
                    os.replace(stream.name,target/f'{ident}-{kind}.png')
                    item['sha256'] = sha256(data).hexdigest()
                elif old.get('company_id')==company_id and old.get('sha256'):
                    item['sha256'] = old['sha256']
                packet[kind] = item
            if authority()!=access:
                raise ValueError('The approved profile changed.')
            save(output,packet)
