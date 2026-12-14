"""Optional weekly signal exchange. No enrollment, no network.

The existing closeout can call sync once. Keep the batch stable across a lost
receipt. Never hold the review file lock across network I/O or print receipts.
"""
from datetime import datetime, timedelta
import json
from pathlib import Path
from urllib import request
from urllib.parse import urlsplit

import backend_metrics
from usage_reporting import edit_lock
from weekly_review import (ACCESS, Scope, buckets, clock, locked, persist, sample,
                           require, select, sharing, valid_row)


class ReceiptRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Only the content-service GET can follow the initial POST. Never
        # forward a bearer key to another URL, including other deployments.
        parts = urlsplit(newurl)
        require(code in (302, 303) and req.get_method() == 'POST'
                and parts.scheme == 'https' and parts.netloc == 'script.googleusercontent.com')
        return request.Request(newurl, method='GET')


def post_json(endpoint, payload):
    req = request.Request(endpoint, data=json.dumps(payload, allow_nan=False).encode(),
                          headers={'Content-Type':'application/json'}, method='POST')
    with request.build_opener(ReceiptRedirect()).open(req, timeout=12) as response:
        raw = response.read(64001)
        require(response.status == 200 and len(raw) <= 64000)
    return json.loads(raw)


def exchange(scope, post, action, body, verify):
    def verified(value):
        return (type(value) is dict and value.get('ok') is True and
                type(value.get('schema')) is int and value['schema'] == 1 and verify(value))
    packet = dict(route='signal_review', schema=1, action=action, key=scope.key, **body)
    scope.current()
    reply = backend_metrics.transport(scope.folder, 'review_'+action, post, scope.endpoint, packet, verified)
    require(verified(reply))
    return reply


def pull(scope, post):
    rows = {}
    cursor = None
    for _ in range(5):
        def valid(page):
            items = page.get('examples')
            return (set(page) == {'ok','schema','examples','next'} and type(items) is list
                    and len(items) <= 100 and all(valid_row(row, scope.due) for row in items)
                    and len({row['id'] for row in items} | rows.keys()) == len(rows)+len(items)
                    and (page['next'] is None or (items and page['next'] == items[-1]['id'])))
        page = exchange(scope, post, 'pull', dict(week=scope.due, cursor=cursor), valid)
        rows.update((r['id'],r) for r in page['examples'])
        cursor = page['next']
        if cursor is None:
            return list(rows.values())
    raise ValueError('Incomplete review feed')


def result(state):
    return {'state':state, 'sent':state=='sent'}


def deliver(scope, post):
    with locked(scope) as data:
        if not scope.reviewer and not sharing(scope, data):
            return result('off')
        week = data['weeks'].setdefault(scope.due,{})
        if len(week.get('votes',{})) >= 5 or week.get('sent'):
            return result('complete')
        if scope.reviewer:
            if (week.get('channel') == scope.channel and not week.get('sync_issue')
                    and week.get('pulled') == scope.day.isoformat()):
                if week.get('ratings') and len(week['ratings']) == len(sample(scope,data,week,scope.due)):
                    return result('complete')
                return result('current')
        else:
            # An uncertain send is never re-created under a new consent.
            session = data['sharing']['session']
            if week.get('source') != session or not week.get('local'):
                return result('empty')
            batch = week.get('batch') or select(week['local'], data['salt'])
            require(type(batch) is list and 1 <= len(batch) <= 5
                    and all(valid_row(r,scope.due) and r['role']==scope.role and r in week['local'] for r in batch))
            ids = [r['id'] for r in batch]
            require(len(set(ids)) == len(ids))
        if ('attempted' in week and
                scope.now - datetime.fromisoformat(week['attempted']) < timedelta(minutes=15)):
            return result('waiting')
        week['attempted'] = scope.now.isoformat()
        if scope.reviewer:
            week['sync_issue'] = True
        else:
            week['batch'] = batch
        persist(scope, data)

    if scope.reviewer:
        rows = pull(scope, post)
    else:
        with locked(scope) as latest:
            require(sharing(scope, latest) and latest['sharing']['session'] == session
                    and latest['weeks'][scope.due]['batch'] == batch)
        exchange(scope, post, 'submit', dict(examples=batch),
                 lambda r: set(r) == {'schema','ok','ids'} and r['ids'] == ids)

    with locked(scope) as data:
        week = data['weeks'][scope.due]
        if scope.reviewer:
            pool = buckets(rows, data['salt'])
            if week.get('channel') == scope.channel:
                voted = week.get('votes',{})
                # Keep the original voted facts when a later batch changes the shortlist.
                received = {r['id']:r for r in rows}
                for old in week.get('team',[]):
                    if old['id'] in voted and old['id'] in received:
                        require(received[old['id']] == old)
                        if old not in pool:
                            pool.append(old)
            week.update(team=pool, channel=scope.channel,
                        pulled=scope.day.isoformat(), sync_issue=False)
        else:
            require(sharing(scope, data) and data['sharing']['session'] == session and week['batch'] == batch)
            week['sent'] = True
        persist(scope, data)
    return result('updated' if scope.reviewer else 'sent')


def sync(root, *, now=None, post=post_json):
    try:
        folder = Path(root)/'workspace/personal'
        if not (folder/ACCESS).is_file():
            return result('off')
        scope = Scope(root, None, now or clock())
        if not scope.active or not scope.key:
            return result('off')
        lock = '.weekly-review-sync.lock'
        require(not (folder/lock).is_symlink())
        with edit_lock(folder, lock):
            return deliver(scope, post)
    except FileExistsError:
        return result('busy')
    except Exception:
        # Transport exceptions and invalid receipts may contain private data.
        return result('unavailable')
