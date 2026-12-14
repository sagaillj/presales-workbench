"""Body-free local backend telemetry. No model, network, or source-content reads."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import sqlite3
import time
from urllib.parse import urlsplit
import uuid

ROUTES = {'/api/'+name: name for name in (
    'signal-pilot','private-review','weekly-review','state','operations','usage-reporting','maintainer-usage','career-opportunities',
    'review-failure-reporting','review-notice','task-archive','archive',
    'automation-features','value-assumptions','progress','communications',
    'weekly-suggestions','card-order','product-feedback','workbench-update',
    'run-metrics','review-health','local-changes','onboarding','release','handoff')}
SPANS = {'review_submit','review_pull','usage_delivery','usage_pull'}
CLI = {'weekly-review','pilot-capture','pilot-status','pilot-leadership','private-brief','dossier-update','dossier-show','qci-capture','qci-weekly','deal-scan','deal-review','record','start','heartbeat','finish','status','eval-prompt','eval','usage-send','career-status','career-import','ingest-usage','team-usage','codex-status','bind-codex-thread','daily-start','daily-heartbeat','daily-finish'}
BOUNDS = (1,5,10,25,50,100,250,500,1000,2500,5000,10000)


def now():
    return datetime.now(timezone.utc)


@contextmanager
def database(folder):
    folder=Path(folder);path=folder/'backend-metrics.sqlite3'
    if folder.is_symlink() or path.is_symlink():raise ValueError('Unsafe metric storage')
    folder.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=2)
    try:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS daily (day TEXT, kind TEXT, operation TEXT, outcome TEXT, count INTEGER, total_ms REAL, max_ms REAL, request_bytes INTEGER, response_bytes INTEGER, histogram TEXT, PRIMARY KEY(day,kind,operation,outcome))')
            db.execute('CREATE TABLE IF NOT EXISTS traces (id TEXT PRIMARY KEY, at TEXT, kind TEXT, operation TEXT, outcome TEXT, elapsed_ms REAL, request_bytes INTEGER, response_bytes INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,value TEXT)')
            db.execute('BEGIN IMMEDIATE')  # Serialize read-modify-write counters across request threads.
            yield db
    finally:db.close()


def record(folder,kind,operation,outcome,elapsed_ms,request_bytes=0,response_bytes=0,observed=None):
    """Strict enums prevent paths, query strings, error bodies or names entering storage."""
    at=observed or now()
    if kind=='http':
        if operation not in {method+' '+route for method in ('GET','POST') for route in {*ROUTES.values(),'other_api'}}:raise ValueError('Unknown operation')
        if outcome not in {str(n) for n in range(100,600)}|{'unhandled'}:raise ValueError('Unknown outcome')
    elif kind=='transport':
        if operation not in SPANS or outcome not in {'verified','unverified','exception'}:raise ValueError('Unknown transport')
    elif kind=='cli':
        if operation not in CLI or outcome not in {'completed','failed'}:raise ValueError('Unknown CLI operation')
    else:raise ValueError('Unknown kind')
    if type(elapsed_ms) not in {int,float} or not 0<=elapsed_ms<=86400000:raise ValueError('Invalid duration')
    if any(type(n) is not int or not 0<=n<=10**12 for n in (request_bytes,response_bytes)):raise ValueError('Invalid byte count')
    elapsed_ms=round(elapsed_ms,3);day=at.astimezone(timezone.utc).date().isoformat()
    with database(folder) as db:
        key=(day,kind,operation,outcome)
        old=db.execute('SELECT count,total_ms,max_ms,request_bytes,response_bytes,histogram FROM daily WHERE day=? AND kind=? AND operation=? AND outcome=?',key).fetchone()
        hist=json.loads(old[5]) if old else [0]*(len(BOUNDS)+1)
        bucket=next((i for i,b in enumerate(BOUNDS) if elapsed_ms<=b),len(BOUNDS));hist[bucket]+=1
        values=(old[0]+1,old[1]+elapsed_ms,max(old[2],elapsed_ms),old[3]+request_bytes,old[4]+response_bytes) if old else (1,elapsed_ms,elapsed_ms,request_bytes,response_bytes)
        db.execute('INSERT OR REPLACE INTO daily VALUES (?,?,?,?,?,?,?,?,?,?)',(*key,*values,json.dumps(hist)))
        # Polls are compact counters, never business operations or a per-poll trace.
        if (kind!='http' or (operation not in ('POST signal-pilot','POST weekly-review') and
                            (not operation.startswith('GET ') or outcome=='unhandled' or int(outcome)>=400))):
            db.execute('INSERT INTO traces VALUES (?,?,?,?,?,?,?,?)',(str(uuid.uuid4()),at.isoformat(),kind,operation,outcome,elapsed_ms,request_bytes,response_bytes))
        if db.execute("SELECT value FROM meta WHERE key='pruned_day'").fetchone()!=(day,):
            db.execute('DELETE FROM daily WHERE day<?',((at-timedelta(days=90)).date().isoformat(),))
            db.execute('DELETE FROM traces WHERE at<?',((at-timedelta(days=7)).isoformat(),))
            db.execute("INSERT OR REPLACE INTO meta VALUES ('pruned_day',?)",(day,))
        db.execute('DELETE FROM traces WHERE rowid<=(SELECT max(rowid)-10000 FROM traces)')


def safe_record(*args,**kwargs):
    try:record(*args,**kwargs)
    except Exception:
        try:(Path(args[0])/'backend-metrics-warning.json').write_text(json.dumps({'state':'logging_unavailable','observed_at':now().isoformat()}))
        except OSError:pass


def summary(folder):
    result={'available':True,'days':7,'rows':[],'recent':[],'local_only':True,
        'note':'Actual backend observations. Read/poll counts are not tasks, reviews or model calls. Durations are wall time; p95 is a histogram upper bound. Raw paths, query strings, bodies, identities and errors are excluded. No assistant tokens are used to collect these metrics.',
        'provider_usage':'Token/credit/USD counters require attributable exposed provider observations; backend requests do not reveal them.'}
    if not (Path(folder)/'backend-metrics.sqlite3').exists():return result
    try:
        with database(folder) as db:
            rows=db.execute('SELECT kind,operation,outcome,count,total_ms,max_ms,request_bytes,response_bytes,histogram FROM daily WHERE day>=?',((now()-timedelta(days=6)).date().isoformat(),)).fetchall()
            grouped={}
            for kind,op,outcome,count,total,maximum,req,res,hist in rows:
                row=grouped.setdefault((kind,op,outcome),{'kind':kind,'operation':op,'outcome':outcome,'count':0,'total_ms':0,'max_ms':0,'request_bytes':0,'response_bytes':0,'histogram':[0]*(len(BOUNDS)+1)})
                for key,val in [('count',count),('total_ms',total),('request_bytes',req),('response_bytes',res)]:row[key]+=val
                row['max_ms']=max(row['max_ms'],maximum);row['histogram']=[a+b for a,b in zip(row['histogram'],json.loads(hist))]
            for row in grouped.values():
                running=0
                for index,count in enumerate(row.pop('histogram')):
                    running+=count
                    if running>=row['count']*.95:
                        row['p95_upper_ms']=BOUNDS[index] if index<len(BOUNDS) else None;break
                row['mean_ms']=round(row['total_ms']/row['count'],3);row['total_ms']=round(row['total_ms'],3)
            result['rows']=sorted(grouped.values(),key=lambda x:(x['kind'],x['operation'],x['outcome']))
            result['recent']=[dict(zip(('id','at','kind','operation','outcome','elapsed_ms','request_bytes','response_bytes'),r)) for r in db.execute('SELECT * FROM traces ORDER BY rowid DESC LIMIT 30')]
    except Exception:result.update(available=False,note='Backend metrics unavailable. Existing work is preserved.')
    result['logging_warning']=(Path(folder)/'backend-metrics-warning.json').exists()
    return result


def transport(folder,operation,post,endpoint,payload,verified):
    started=time.perf_counter();outcome='exception';result=None
    try:
        result=post(endpoint,payload);outcome='verified' if verified(result) else 'unverified';return result
    finally:
        try:
            # Measure byte counts without persisting the serialized values.
            safe_record(folder,'transport',operation,outcome,(time.perf_counter()-started)*1000,
                        len(json.dumps(payload).encode()),len(json.dumps(result).encode()) if result is not None else 0)
        except Exception:pass  # Telemetry cannot alter transport success/failure.


@contextmanager
def cli(folder,operation):
    start=time.perf_counter();outcome='failed'
    try:
        yield
        outcome='completed'
    finally:safe_record(folder,'cli',operation,outcome,(time.perf_counter()-start)*1000)



class HandlerMetrics:
    """Mixin for actual HTTP entry points. Subclasses supply a local folder only."""
    def handle_one_request(self):
        started=time.perf_counter();self._metric_status='unhandled';self._metric_response_bytes=0
        try:return super().handle_one_request()
        finally:
            path=urlsplit(getattr(self,'path','')).path
            method=getattr(self,'command','')
            if path.startswith('/api/') and method in {'GET','POST'}:
                try:
                    folder=self.metrics_folder()
                    if folder is not None:
                        raw=self.headers.get('Content-Length','0') if getattr(self,'headers',None) else '0'
                        size=int(raw) if raw.isdecimal() and len(raw)<13 else 0
                        safe_record(folder,'http',method+' '+ROUTES.get(path,'other_api'),self._metric_status,
                            (time.perf_counter()-started)*1000,size,self._metric_response_bytes)
                except Exception:pass

    def send_response(self,code,message=None):
        self._metric_status=str(code)
        return super().send_response(code,message)

    def send_header(self,keyword,value):
        if keyword.casefold()=='content-length' and str(value).isdecimal():self._metric_response_bytes=int(value)
        return super().send_header(keyword,value)
