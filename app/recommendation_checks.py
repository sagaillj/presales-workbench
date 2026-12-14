"""Local presentation checks. Preserve source facts, explicit duties, notes and saved drafts."""
from datetime import datetime, timedelta, timezone
import re
from urllib.parse import unquote, urlsplit

from hourly_qci import SENSITIVE
from manager_continuity import HOSTS, obj, rows, source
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


def current_evidence(row,at):
    if row.get('advice_gap_at') is not None:
        gap=stamp(row['advice_gap_at'])
        if not gap or at<=gap:
            return False
    for key in ('latest_reply_at','source_modified_at','scope_changed_at'):
        if row.get(key) is not None:
            latest=stamp(row[key])
            if not latest or latest>at:
                return False
    return True


def evidence_link(value, hosts):
    """Cite a specific native item, never a provider home page or a channel alone."""
    link = source(value, hosts)
    if not link or link != value or SENSITIVE.search(unquote(link)) or re.search(r'[\s\\\x00-\x1f]',link):
        return None
    parsed=urlsplit(link)
    path=parsed.path.strip('/')
    try:
        if parsed.port is not None or parsed.username is not None:
            return None
    except ValueError:
        return None
    if not path:
        return None
    if parsed.hostname.endswith('.slack.com') or parsed.hostname=='slack.com':
        if not re.fullmatch(r'archives/[A-Za-z0-9]+/p[0-9]+|client/[^/]+/[^/]+/.+',path):
            return None
    if parsed.hostname=='mail.google.com' and not (
            re.fullmatch(r'(?:[^/]+/)+[a-zA-Z0-9:_-]{6,}',parsed.fragment)
            or re.search(r'(?:^|&)th=[a-zA-Z0-9_-]{6,}(?:&|$)',parsed.query)):
        return None
    if parsed.hostname in ('google.com','www.google.com'):
        return None
    return link


def linked(url,portal,deal):
    if not evidence_link(url,HOSTS):
        return False
    parts=urlsplit(url)
    if parts.hostname=='hubspot.com' or parts.hostname.endswith('.hubspot.com'):
        match=re.match(r'/contacts/(\d+)/(?:record/0-3|deal)/(\d+)(?:/|$)',parts.path)
        if match and (portal and str(portal)!=match[1] or deal and str(deal)!=match[2]):
            return False
    return True


def supported(task,brief,profile,now,*,canonical=None):
    """A direct request needs one current, traceable source. Trends have stricter checks."""
    # Keep both copies in scope. A merged dict can erase a changed owner,
    # a newer reply or a conflicting deal on either side of a sparse update.
    canonical=canonical or {}
    context=(task,canonical,brief)
    ident=task.get('task_id') or task.get('id')
    portal=obj(profile.get('hubspot')).get('portal_id')
    deals={str(row['deal_id']) for row in context if row.get('deal_id')}
    if (any(disputed(x) for x in context) or len(deals)>1 or
            any(row.get('task_id') and row['task_id']!=ident for row in context) or
            any(row.get('portal_id') and str(row['portal_id'])!=str(portal) for row in context)):
        return False
    deal=next(iter(deals),None)
    owner=obj(profile.get('identity'))
    if owner.get('verified') is not True or not isinstance(owner.get('email'),str) or '@' not in owner['email']:
        return False
    if any('owner_email' in x and str(x['owner_email']).casefold()!=owner['email'].casefold()
           for x in context):
        return False
    at=stamp(brief.get('as_of') or brief.get('checked_at'))
    if not at or not timedelta(0)<=now-at<MAX_AGE:
        return False
    if not all(current_evidence(row,at) for row in context):
        return False
    requests=rows(brief.get('requests'))
    if any(r.get('contradicted') or r.get('conflicting_evidence') or r.get('scope_changed')
           or not current_evidence(r,at) for r in requests):
        return False
    if requests and not any(not disputed(r) and linked(r.get('url') or r.get('source_url'),portal,deal)
                            for r in requests):
        return False
    links=[x.get('url') or x.get('source_url') for x in
           requests+rows(brief.get('sources')) if not disputed(x)]
    links.extend(row.get(key) for row in context for key in ('source_url','deal_url'))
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
            for key in ('recommended_answer','recommendation'):
                advice=brief.get(key)
                if isinstance(advice,str) and advice.strip():
                    versions.append((card,brief,advice))
        if not versions:
            continue
        # A duplicate plan view cannot outvote a newer source gap or resurface a stale copy.
        if (ident not in communications and not disputed(original) and not any(map(disputed,cards))
                and len({text.strip() for _,_,text in versions})==1
                and all(specific(text) and supported(card,brief,profile,now,canonical=original)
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
