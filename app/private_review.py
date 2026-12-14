"""Read-only local projections. No personal evidence in team, tasks or usage responses."""
from datetime import datetime, timezone
from hashlib import sha256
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
    except (ValueError,TypeError,KeyError,OSError,AttributeError,OverflowError):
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
        fields = ('name','source_url','change','blocker','se_work','next_step','precedent')
        result['deals'] = [{k:d.get(k) for k in fields} for d in deals
                           if d.get('owner_email')==email.casefold() or role=='manager' and d.get('precedent')]
    else:
        result['brief'] = optional(one_on_one.summary,root,profile,deals,projects,now=now)
    return result
