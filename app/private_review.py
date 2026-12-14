"""Read-only local projections. No personal evidence in team, tasks or usage responses."""
from datetime import datetime, timezone
from hashlib import sha256
import re
import deal_dossiers
import one_on_one
import ooo_coverage
import qci_review
import workbench_edition
from usage_reporting import read

VIEWS = ('work','profile','quarter','previous-quarter','year','previous-year')


def optional(function,*args,**kwargs):
    try:
        return function(*args,**kwargs)
    except (ValueError,TypeError,KeyError,OSError,AttributeError,OverflowError,RuntimeError):
        return {}


def view(root, role, page, *, now=None):
    now = now or datetime.now(timezone.utc)
    profile = read(root/'workspace/profile.json',{})
    identity = profile.get('identity') or {}
    email = identity.get('email')
    if (role not in ('ic','manager') or page not in VIEWS or profile.get('mode','personal')!='personal'
            or identity.get('verified') is not True or not email
            or workbench_edition.public(profile.get('edition'),email,now=now)['edition']!=role):
        return None
    result = {'binding':sha256((role+'|'+email.casefold()).encode()).hexdigest()[:24]}
    if page!='work':
        period = None if page=='profile' else page
        result['qci'] = optional(qci_review.summary,root,profile,period=period,now=now)
        projects = result['qci'].pop('recent_projects',[])
        if period or role=='manager':
            return result
    deals = optional(deal_dossiers.summary,root,profile,now=now).get('deals',[])
    if page=='work':
        result['coverage'] = optional(ooo_coverage.summary,root,profile,now=now,deals=deals).get('items',[])
        fields = ('name','source_url','change','blocker','se_work','next_step')
        preview = {}
        if (root/'workspace/personal/signal-pilot.json').is_file():
            import signal_pilot
            preview = optional(signal_pilot.inline,root,profile,deals,now=now)
        result['deals'] = []
        for deal in deals:
            technical = preview.get('technical',{}).get(deal['source_url'])
            if deal.get('owner_email')==email.casefold() or role=='manager' and technical:
                row = {k:deal.get(k) for k in fields}
                win = deal.get('precedent') or {}
                if (role=='ic' and preview.get('preview') and win.get('buyer_response') in ('liked','disliked')
                        and deal.get('se_owner_id')==str(profile['hubspot']['owner_id'])):
                    row['precedent'] = {k:win[k] for k in ('buyer_response','lesson','artifact_url','source_url')}
                if technical:
                    row['technical'] = technical
                    if technical['accepted']==technical['total']:
                        # Acceptance invalidates a generic repeat-demo suggestion, not a scheduled task.
                        row.pop('precedent',None)
                        if re.search(r'\b(?:repeat|redo|rerun|re-run|another) (?:the |a )?demo\b',
                                     row.get('next_step') or '',re.I):
                            row['next_step'] = ''
                result['deals'].append(row)
    else:
        result['brief'] = optional(one_on_one.summary,root,profile,deals,projects,now=now)
    return result
