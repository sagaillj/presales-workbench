"""Private QCI drafts and weekly evidence. No provider access, jobs or messages."""
from datetime import date, datetime, timedelta, timezone
import argparse
import json
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import automation_preferences
import hourly_qci as evidence
from manager_policy import source_enabled
from operations import clock, digest
from usage_reporting import edit_lock, read, save


def obj(value):
    return value if isinstance(value,dict) else {}


def owner_for(profile):
    if not isinstance(profile,dict):
        return ''
    identity = obj(profile.get('identity'))
    try:
        active = automation_preferences.state(profile)['features']['weekly_qci_reviews']
    except (TypeError,AttributeError):
        return ''
    modules = obj(obj(profile.get('preferences')).get('modules'))
    if (profile.get('mode','personal') != 'personal' or identity.get('verified') is not True
            or modules.get('weekly_qci',True) is not True
            or active is not True):
        return ''
    return evidence.text(identity.get('email')).casefold()


def local_zone(profile):
    zone = (obj(profile.get('schedules')).get('timezone')
            or obj(profile.get('organization')).get('timezone') or 'UTC')
    return ZoneInfo(zone)


def local_records(folder, owner, profile, through):
    """Read the owner ledger only. No access to team notes, transcripts or shared feeds."""
    if (folder/evidence.FILE).is_symlink():
        return []
    ledger = read(folder/evidence.FILE,{})
    if not isinstance(ledger,dict) or evidence.text(ledger.get('owner_email',owner)).casefold()!=owner:
        return []
    zone = local_zone(profile)
    records = []
    for key,row in obj(ledger.get('items')).items():
        if not ledger.get('owner_email') or obj(row).get('dismissed') is True:
            continue
        item = evidence.normalize(row,owner)
        if not item:
            continue
        source = evidence.source(item['source_url'])
        # Keep private history intact when a grant is removed, but stop projecting it.
        if not source_enabled(profile,source,recurring=False):
            continue
        try:
            observed = clock(item['at'])
            day = observed.astimezone(zone).date()
        except (ValueError,OverflowError):
            continue
        if observed <= through:
            records.append({**item,'key':key,'day':day,'observed':observed})
    return sorted(records,key=lambda x:x['observed'],reverse=True)


def collapse(rows, profile):
    projects = {}
    for row in rows:
        if row['kind']=='contribution':
            projects.setdefault(row['project_id'],[]).append(row)
    output = []
    for key,group in projects.items():
        latest = group[0]
        # A later explicit correction supersedes an earlier outcome.
        decision = next((r for r in group if 'outcome_verified' in r),{})
        proof = decision if decision.get('outcome_verified') else None
        scope = latest.get('scope','unknown')
        if not obj(profile.get('identity')).get('title') and not obj(profile.get('organization')).get('role_lane'):
            scope='unknown'
        output.append(dict(id=key,title=latest['title'],action=latest['action'],
                           beneficiary=latest['beneficiary'],scope=scope,date=latest['day'].isoformat(),
                           source_url=latest['source_url'],count=len(group),
                           basis=latest.get('scope_basis','') if scope=='expanded' else '',
                           outcome=proof['outcome'] if proof else '',
                           outcome_url=proof['source_url'] if proof else ''))
    return output


def _goal_key(value):
    return ' '.join(evidence.text(value,4000).casefold().split())


def _goals(profile):
    goals = obj(profile.get('qci')).get('goals')
    if not isinstance(goals,list):
        return {}
    return {_goal_key(g):g.strip() for g in goals if _goal_key(g)}


def render(rows, initiatives, profile, start, end):
    # Quotes, raw recordings and other people's private notes never enter this draft.
    lines = [f'Personal review · {start} – {end}']
    gaps = []
    goals = _goals(profile)
    unmatched = [r for r in rows if r['kind']=='goal_progress' and _goal_key(r['goal_reference']) not in goals]
    rows = [r for r in rows if r['kind']!='goal_progress' or _goal_key(r['goal_reference']) in goals]
    if initiatives:
        lines += ['', 'Collaboration and leadership']
        # Keep the editable first pass short. All projects remain browsable.
        strongest = sorted(initiatives,key=lambda i:(bool(i['outcome']),i['scope']=='expanded'),reverse=True)
        for item in strongest[:5]:
            lines.append(f"- {item['title']} — {item['action']} ({item['beneficiary']})")
            if item['basis']:
                lines.append(f"  Beyond my role — {item['basis']}")
            lines.append(f"  {item['date']} · {item['source_url']}")
            if item['outcome']:
                lines.append(f"  {item['outcome']}")
                if item['outcome_url'] != item['source_url']:
                    lines.append(f"  {item['outcome_url']}")
    for kind,title in [('goal_progress','Goal progress'),('positive_feedback','Recognition'),
                       ('development','Development')]:
        examples = [r for r in rows if r['kind']==kind][:3]
        if examples:
            lines += ['',title]
        for row in examples:
            if kind=='development':
                prefix = row['action']
            elif kind=='goal_progress':
                prefix = 'I made progress on '+goals[_goal_key(row['goal_reference'])]
            else:
                prefix = 'I received feedback from '+row['author']
            lines.append(f"- {prefix} — {row['relevance']}\n  {row['day']} · {row['source_url']}")
    if unmatched:
        for item in unmatched[:3]:
            gaps.append(f"Which agreed goal does this example support? {item['day']} · {item['source_url']}")
    elif not goals:
        gaps.append('Confirm the review goals before claiming progress against them.')
    elif not any(r['kind']=='goal_progress' for r in rows):
        gaps.append('Which saved example demonstrates progress against an agreed goal?')
    if not any(r['kind']=='development' for r in rows):
        gaps.append('What would I change next time, and what would show improvement?')
    pending=[item['title'] for item in initiatives if not item['outcome']]
    if pending:
        gaps.append('What changed for someone else after '+pending[0]+'?')
    if gaps:
        lines += ['', 'Evidence to check', *['- '+gap for gap in gaps]]
    return '\n'.join(lines), gaps


def summary(root, profile, *, period='quarter', now=None):
    """Render from saved observations only. A preview never drafts a review."""
    if period not in (None,'quarter','year','annual','previous-quarter','previous-year'):
        raise ValueError('Choose the current or previous quarter or year')
    owner = owner_for(profile)
    if not owner:
        return {}
    now = now or datetime.now(timezone.utc)
    through = now.astimezone(local_zone(profile)).date()
    year = through.replace(month=1,day=1)
    previous_year = year.replace(year=year.year-1)
    quarter = through.replace(month=1+3*((through.month-1)//3),day=1)
    start = year if period in ('year','annual') else quarter
    if period == 'previous-year':
        start,through = previous_year,year-timedelta(days=1)
    elif period == 'previous-quarter':
        through = quarter-timedelta(days=1)
        start = through.replace(month=through.month-2,day=1)
    data = local_records(Path(root)/'workspace/personal', owner, profile, now)
    rows = [r for r in data if start<=r['day']<=through]
    initiatives = collapse(rows,profile)
    draft,gaps = render(rows,initiatives,profile,start,through) if period and rows else ('',[])
    if period is None:
        # The past seven local days can straddle a quarter boundary.
        recent=[r for r in data if r['day']>=through-timedelta(days=6)]
        goals=_goals(profile)
        examples=[{'date':r['day'].isoformat(),'text':r.get('action',r['relevance']),
                   'source_url':r['source_url']} for r in recent if r['kind']!='contribution'
                  and (r['kind']!='goal_progress' or _goal_key(r['goal_reference']) in goals)]
        return dict(period='quarter',start=start.isoformat(),end=through.isoformat(),
                    initiatives=initiatives,draft='',gaps=[],recent=examples[:5],
                    recent_projects=collapse(recent,profile),
                    has_evidence=any(r['day']>=previous_year for r in data))
    return dict(period=period or 'quarter',start=start.isoformat(),end=through.isoformat(),
                initiatives=initiatives,draft=draft,gaps=gaps,
                has_evidence=bool(rows))


def capture(root, profile, packet, *, now=None):
    """Existing authorized daily review only. Validate the exact owner and source scope."""
    owner=owner_for(profile)
    if not owner or evidence.text(obj(packet).get('owner_email')).casefold()!=owner:
        raise ValueError('Check QCI settings and the verified owner')
    rows=packet.get('qci_evidence')
    if not isinstance(rows,list) or not 1<=len(rows)<=64:
        raise ValueError('Supply one to 64 changed observations')
    current=now or datetime.now(timezone.utc)
    allowed={key for key in ('slack','email','crm','meeting_notes','qci') if source_enabled(profile,key)}
    expected={}
    for row in rows:
        item=evidence.normalize(row,owner)
        if (not item or evidence.source(item['source_url']) not in allowed or clock(item['at'])>current):
            raise ValueError('Check QCI source access, clock, attribution and required fields')
        key=evidence.identity(item)
        if key in expected and expected[key]!=item:
            raise ValueError('Reconcile conflicting claims about the same observation')
        expected[key]=item
    folder=Path(root).resolve()/'workspace/personal'
    changed=evidence.stage(folder,packet,owner,allowed=allowed,through=current)
    saved={evidence.identity(row):row for row in local_records(folder,owner,profile,current)}
    for key,item in expected.items():
        if key not in saved or any(saved[key].get(k)!=v for k,v in item.items()):
            raise ValueError('Could not verify saved QCI evidence. Preserve earlier files and reconcile.')
    return {'changed':changed,'verified':len(expected)}


def week_payload(folder, profile, end, now):
    """Stable, source-linked weekly packet. Raw messages stay in the owner ledger."""
    owner = owner_for(profile)
    if not owner or end > now.astimezone(local_zone(profile)).date():
        raise ValueError('Verify the owner, current date and weekly QCI preference')
    start = end - timedelta(days=end.weekday())
    goals = _goals(profile)
    rows = [r for r in local_records(folder,owner,profile,now) if start <= r['day'] <= end
            and (r['kind']!='goal_progress' or _goal_key(r['goal_reference']) in goals)]
    if not rows:
        raise ValueError('No linked weekly evidence. Report coverage or no matches instead.')
    review = {'id':'qci-'+start.isoformat(), 'week_start':start.isoformat(),'week_end':end.isoformat(),
              'highlights':[], 'lowlights':[], 'initiatives':collapse(rows,profile)}
    for row in rows:
        section = 'lowlights' if row['kind']=='development' else 'highlights'
        review[section].append({'evidence_id':row['key'],'text':row.get('action',row['relevance']),
                                'source_url':row['source_url'],'date':row['day'].isoformat()})
    return {'owner_email':owner, 'coaching':{'weekly_reviews':[review]}}


def weekly(root, profile, end, *, now=None):
    """Keep previous snapshots intact. Point one index entry per week at the newest cutoff."""
    folder=Path(root).resolve()/'workspace/personal'
    current=now or datetime.now(timezone.utc)
    packet=week_payload(folder,profile,end,current)
    week=packet['coaching']['weekly_reviews'][0]
    rel=Path('qci/verified')/(week['week_end']+'-'+digest(packet)+'.json')
    index=folder/rel.parent/'index.json'
    if index.resolve()!=index or (folder/rel).is_symlink():
        raise ValueError('Keep QCI evidence in the private workspace')
    today=current.astimezone(local_zone(profile)).date()
    if (today-end).days>7:
        raise ValueError('Verify this review week or its due catch-up')
    with edit_lock(folder,'.qci-weekly.lock',wait=True):
        catalog=read(index,{'owner_email':packet['owner_email'],'weeks':{}})
        if obj(catalog).get('owner_email')!=packet['owner_email'] or not isinstance(catalog.get('weeks'),dict):
            raise ValueError('Check weekly evidence ownership and index')
        prior=catalog['weeks'].get(week['week_start'])
        if prior is not None and not isinstance(prior,str):
            raise ValueError('Check the existing weekly index entry')
        if prior and prior>rel.as_posix() and not prior.startswith('qci/verified/'+week['week_end']+'-'):
            raise ValueError('Keep the later verified weekly cutoff')
        if not (folder/rel).exists():
            save(folder/rel,packet)
        elif read(folder/rel,{}) != packet:
            raise ValueError('Keep the modified packet and reconcile with its owner')
        if prior!=rel.as_posix():
            catalog['weeks'][week['week_start']]=rel.as_posix()
            save(index,catalog)
        verify_week(folder,folder/rel,current,profile=profile)
    return {'evidence_path':rel.as_posix(),'examples':len(week['highlights'])+len(week['lowlights']),'changed':prior!=rel.as_posix()}


def verify_week(folder, path, finished, *, profile=None, current_week=False):
    """A receipt must resolve to the indexed week and current private Coaching evidence."""
    if profile is None:
        profile=read(folder.parent/'profile.json',{})
    base=folder/'qci/verified'
    if path.parent!=base or base.resolve()!=base or path.is_symlink() or (base/'index.json').is_symlink():
        raise ValueError('Use the verified QCI weekly packet path')
    end=date.fromisoformat(path.name[:10])
    current=finished.astimezone(local_zone(profile)).date()
    if not 0 <= (current-end).days <= (current.weekday() if current_week else 7):
        raise ValueError('Verify this review week or its due catch-up')
    expected=week_payload(folder,profile,end,finished)
    week=expected['coaching']['weekly_reviews'][0]
    catalog=read(base/'index.json',{})
    if (path.name!=week['week_end']+'-'+digest(expected)+'.json' or read(path,{})!=expected
            or obj(catalog).get('owner_email')!=expected['owner_email']
            or obj(catalog.get('weeks')).get(week['week_start'])!=path.relative_to(folder).as_posix()):
        raise ValueError('Reconcile weekly QCI packet, index and owner-visible evidence')


def main():
    import backend_metrics
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('capture','weekly'))
    parser.add_argument('input',help='Private delta JSON path or weekly through-date YYYY-MM-DD')
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    folder=root/'workspace/personal'
    try:
        with backend_metrics.cli(folder,'qci-'+args.action):
            profile=read(folder.parent/'profile.json',{})
            if args.action=='capture':
                path=Path(args.input).resolve()
                if not path.is_relative_to(folder.resolve()) or path.stat().st_size>500000:
                    raise ValueError('Use a bounded owner receipt under workspace/personal')
                result=capture(root,profile,read(path,{}))
            else:
                result=weekly(root,profile,date.fromisoformat(args.input))
            print(json.dumps(result))
    except (ValueError,TypeError,OSError,ZoneInfoNotFoundError) as exc:
        parser.error(str(exc))


if __name__=='__main__':
    main()
