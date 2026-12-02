"""Real HTTP and transport observations with synthetic content and no network sends."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import backend_metrics as metrics
import operations


class BackendMetricsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.folder=Path(self.tmp.name)

    def test_actual_http_counters_do_not_store_bodies_queries_or_count_business_work(self):
        folder=self.folder
        class Handler(metrics.HandlerMetrics,BaseHTTPRequestHandler):
            def metrics_folder(self):return folder
            def log_message(self,*args):pass
            def do_GET(self):
                self.send_response(200);self.send_header('Content-Length','2');self.end_headers();self.wfile.write(b'{}')
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.send_response(400);self.send_header('Content-Length','2');self.end_headers();self.wfile.write(b'{}')
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=False;thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        base='http://127.0.0.1:'+str(server.server_address[1])
        try:
            for _ in range(3):urlopen(base+'/api/state?customer=SECRET_QUERY').read()
            with self.assertRaises(HTTPError) as error:urlopen(Request(base+'/api/SECRET_PATH',data=b'SECRET_BODY'))
            error.exception.read();error.exception.close()
        finally:server.shutdown();server.server_close();thread.join()
        report=metrics.summary(folder);text=json.dumps(report)
        self.assertNotIn('SECRET',text);self.assertNotIn('SECRET',(folder/'backend-metrics.sqlite3').read_bytes().decode('utf8',errors='ignore'))
        self.assertEqual(sum(x['count'] for x in report['rows']),4)
        self.assertEqual(len(report['recent']),1)
        self.assertEqual(report['recent'][0]['operation'],'POST other_api')
        self.assertEqual(report['recent'][0]['request_bytes'],11)
        self.assertEqual(operations.health(folder)['total_attempts'],0)

    def test_transport_records_verified_unverified_and_exceptions_without_payloads(self):
        payload={'admin_key':'SECRET_KEY','report':{'customer':'SECRET_BODY'}}
        for result in [{'accepted':True},{'accepted':False}]:
            self.assertEqual(metrics.transport(self.folder,'usage_delivery',lambda *a:result,'https://example.invalid',payload,lambda r:r['accepted']),result)
        with self.assertRaises(TimeoutError):
            metrics.transport(self.folder,'usage_pull',lambda *a:(_ for _ in ()).throw(TimeoutError('SECRET_ERROR')),'https://example.invalid',payload,lambda r:True)
        report=metrics.summary(self.folder)
        self.assertEqual({r['outcome'] for r in report['recent']},{'verified','unverified','exception'})
        self.assertNotIn('SECRET',json.dumps(report))

    def test_logging_failure_does_not_replace_business_success_or_exception(self):
        with patch.object(metrics,'database',side_effect=OSError('SECRET')):
            self.assertEqual(metrics.transport(self.folder,'usage_delivery',lambda *a:{'accepted':True},'https://example.invalid',{},lambda r:True),{'accepted':True})
            with self.assertRaisesRegex(ValueError,'original'):
                with metrics.cli(self.folder,'career-import'):raise ValueError('original')
        self.assertTrue((self.folder/'backend-metrics-warning.json').exists())
        self.assertNotIn('SECRET',(self.folder/'backend-metrics-warning.json').read_text())

    def test_enums_reject_source_data_and_histogram_is_observed(self):
        with self.assertRaises(ValueError):metrics.record(self.folder,'http','GET /api/customer-secret','200',10)
        for value in [1,3,5,200]:metrics.record(self.folder,'http','GET state','200',value,0,2)
        row=metrics.summary(self.folder)['rows'][0]
        self.assertEqual(row['count'],4);self.assertEqual(row['mean_ms'],52.25);self.assertEqual(row['p95_upper_ms'],250)
        self.assertEqual(metrics.summary(self.folder)['recent'],[])

    def test_concurrent_requests_preserve_every_observed_counter(self):
        from concurrent.futures import ThreadPoolExecutor
        def write(_):metrics.record(self.folder,'http','GET state','200',3)
        with ThreadPoolExecutor(max_workers=8) as pool:list(pool.map(write,range(80)))
        self.assertEqual(metrics.summary(self.folder)['rows'][0]['count'],80)
        self.assertEqual(metrics.summary(self.folder)['recent'],[])

    def test_cli_is_technical_activity_and_does_not_create_business_attempts(self):
        with metrics.cli(self.folder,'status'):pass
        self.assertEqual(metrics.summary(self.folder)['rows'][0]['kind'],'cli')
        self.assertEqual(operations.health(self.folder)['total_attempts'],0)


if __name__=='__main__':unittest.main()
