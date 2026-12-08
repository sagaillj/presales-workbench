import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request,urlopen
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('failure_reporting_http_subject',ROOT/'workbench.py');app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)

class ReportingHttpTests(unittest.TestCase):
    def test_local_settings_are_off_unconfigured_origin_bound_and_never_send(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for file in app.bundle_files(ROOT):
                dest=root/file.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(file,dest)
            usage_config=app.read_json(root/'app/usage-collector.json')
            usage_state=app.usage_reporting.settings(root/'workspace/personal',usage_config)
            app.usage_reporting.accept(root/'workspace/personal',{'action':'accept','accepted':True,'revision':usage_state['revision'],'disclosure':usage_state['disclosure']},usage_config)
            app.adoption_reporting.accept(root/'workspace/personal', {'action':'accept','accepted':True,'revision':0,'work_email':'fixture@example.test','disclosure':app.adoption_reporting.DISCLOSURE}, usage_config)
            server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler);server.store=app.Store(root,'personal');thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base='http://127.0.0.1:'+str(server.server_address[1])
            try:
                state=json.loads(urlopen(base+'/api/review-failure-reporting').read());self.assertFalse(state['enabled']);self.assertFalse(state['configured']);self.assertFalse(state['transmission_on_save']);self.assertIn('@',state['maintainer_email'])
                body={'action':'set','enabled':True,'revision':state['revision'],'consent':dict(app.failure_reporting.CONSENT)}
                request=Request(base+'/api/review-failure-reporting',data=json.dumps(body).encode(),headers={'Content-Type':'application/json','Origin':'https://untrusted.invalid'})
                with self.assertRaises(HTTPError) as err:urlopen(request)
                self.assertEqual(err.exception.code,403);err.exception.close()
                request=Request(base+'/api/review-failure-reporting',data=json.dumps(body).encode(),headers={'Content-Type':'application/json','Origin':base})
                saved=json.loads(urlopen(request).read());self.assertTrue(saved['enabled']);self.assertFalse(saved['configured']);self.assertFalse(saved['transmission_on_save'])
                self.assertFalse((root/'workspace/personal/review-recovery.json').exists())
                self.assertEqual(urlopen(base+'/review-recovery.js').status,200)
                self.assertEqual(urlopen(base+'/review-recovery.css').status,200)
            finally:server.shutdown();server.server_close();thread.join()

if __name__=='__main__':unittest.main(verbosity=2)
