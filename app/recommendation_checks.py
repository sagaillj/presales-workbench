"""Local presentation checks. Preserve source facts, explicit duties, notes and saved drafts."""
from datetime import datetime, timedelta, timezone
import re
from urllib.parse import unquote, urlsplit

from hourly_qci import SENSITIVE
from manager_continuity import obj, rows, source
from task_freshness import MAX_AGE, stamp
from task_identity import PLAN_LANES

# Match a whole empty instruction. A specific next step can legitimately mention follow-up.
FILLER = re.compile(
    r"(?:(?:please|just|maybe|we should|can (?:we|you)|let['’]s|consider) )*"
    r"(?:follow[ -]?up|check[ -]?in|touch base|circle back|reach out|nudge|ping|keep (?:an eye on|monitoring)|"
    r"discuss|monitor|review|send (?:a )?(?:reminder|follow[ -]?up)|wait|no action(?: needed)?|"
    r"nothing (?:else )?to do|tbd|unknown|n/?a)"
    r"(?: (?:with |on |for )?(?:the )?(?:them|this|it|ae|rep|customer|prospect|buyer|team|deal|"
    r"manager|status|progress|next steps|an? (?:update|reply|response)|later|again|tomorrow|next week))*[.?!]*",re.I)
UNRELIABLE = ('advice_pending','superseded','withdrawn','contradicted','scope_changed','source_unavailable',
              'resolved','already_handled','no_longer_needed','declined','conflicting_evidence')
DENIED = ('verified','latest_context_checked','actionable','same_scope','source_verified','still_needed')


def specific(value):
    if not isinstance(value,str):
        return False
    value=' '.join(value.split())
    return bool(value and any(c.isalnum() for c in value) and not FILLER.fullmatch(value))


def disputed(row):
    return (any(row.get(k) for k in UNRELIABLE) or
            any(k in row and row[k] is not True for k in DENIED) or
            row.get('coverage') in ('partial','unavailable','unknown','stale') or
            row.get('status') in ('obsolete','resolved','closed','withdrawn','declined','superseded'))


def linked(url,portal,deal):
    if (not isinstance(url,str) or len(url)>2000 or not source(url)
            or re.search(r'[\s\\\x00-\x1f]',url) or SENSITIVE.search(unquote(url))):
        return False
    try:
        parts=urlsplit(url)
        if not parts.path.strip('/') or parts.port is not None:
            return False
    except ValueError:
        return False
    if parts.hostname=='app.hubspot.com':
        match=re.match(r'/contacts/(\d+)/(?:record/0-3|deal)/(\d+)(?:/|$)',parts.path)
        if match and (portal and str(portal)!=match[1] or deal and str(deal)!=match[2]):
            return False
    return True


def supported(task,brief,profile,now):
    """A direct request needs one current, traceable source. Trends have stricter checks."""
    if any(disputed(x) for x in (task,brief)):
        return False
    ident=task.get('task_id') or task.get('id')
    deal=task.get('deal_id') or brief.get('deal_id')
    if ((brief.get('task_id') and brief['task_id']!=ident) or
            (brief.get('deal_id') and str(brief['deal_id'])!=str(deal))):
        return False
    owner=obj(profile.get('identity'))
    if owner.get('verified') is not True or not isinstance(owner.get('email'),str) or '@' not in owner['email']:
        return False
    if any('owner_email' in x and str(x['owner_email']).casefold()!=owner['email'].casefold()
           for x in (task,brief)):
        return False
    at=stamp(brief.get('as_of') or brief.get('checked_at') or task.get('verified_at'))
    gap=stamp(task.get('advice_gap_at'))
    if not at or not timedelta(0)<=now-at<MAX_AGE or (gap and at<=gap):
        return False
    for row in (task,brief):
        for key in ('latest_reply_at','source_modified_at','scope_changed_at'):
            if row.get(key) is not None:
                latest=stamp(row[key])
                if not latest or latest>at:
                    return False
    portal=obj(profile.get('hubspot')).get('portal_id')
    requests=rows(brief.get('requests'))
    if requests and not any(not disputed(r) and linked(r.get('url') or r.get('source_url'),portal,deal)
                            for r in requests):
        return False
    links=[x.get('url') or x.get('source_url') for x in
           requests+rows(brief.get('sources')) if not disputed(x)]
    links.extend([brief.get('source_url'),task.get('source_url'),task.get('deal_url')])
    # A supporting external reference must not disqualify a direct native request.
    native=[u for u in links if isinstance(u,str) and source(u)]
    return bool(native and all(linked(u,portal,deal) for u in native))


def project(state,*,now=None):
    """Apply to a fresh personal view only, after task rechecks and before delegation."""
    now=now or datetime.now(timezone.utc)
    plan=obj(state.get('morning_plan'))
    briefs=obj(obj(state.get('task_briefs')).get('items'))
    profile=obj(state.get('profile'))
    communications={r['task_id'] for r in rows(obj(state.get('communications')).get('items'))
                    if isinstance(r.get('task_id'),str) and (r.get('scope_changed')
                    or r.get('status') in ('verified_sent','sent_verified'))}
    tasks={x['id']:x for group in ('tasks','internal_work') for x in rows(state.get(group))
           if isinstance(x.get('id'),str)}
    grouped={}
    for lane in PLAN_LANES:
        for item in rows(plan.get(lane)):
            ident=item.get('task_id') or item.get('id')
            if isinstance(ident,str) and not item.get('orientation_guide'):
                grouped.setdefault(ident,[]).append(item)
    for ident,cards in grouped.items():
        original=tasks.get(ident,{})
        saved=obj(briefs.get(ident))
        versions=[]
        for card in cards:
            brief=saved or obj(card.get('decision_brief'))
            advice=brief.get('recommended_answer') or brief.get('recommendation')
            if isinstance(advice,str) and advice.strip():
                versions.append((card,brief,advice))
        if not versions:
            continue
        # A duplicate plan view cannot outvote a newer source gap or resurface a stale copy.
        if (ident not in communications and not disputed(original) and not any(map(disputed,cards))
                and len({text.strip() for _,_,text in versions})==1
                and all(specific(text) and supported({**card,**original},brief,profile,now)
                        for card,brief,text in versions)):
            continue
        for card in cards:
            card['advice_withheld']=True
            if isinstance(card.get('recommendation'),str):
                card.pop('recommendation',None)
        for _,brief,_ in versions:
            for key in ('recommended_answer','recommendation'):
                if isinstance(brief.get(key),str):
                    brief.pop(key,None)
