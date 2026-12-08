"""Synthetic release activation and user-consent migration, with no network calls."""
from copy import deepcopy
from datetime import timedelta
import json
import hashlib
import shutil
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
import operations
import usage_reporting as usage
import usage_reporting_v2 as provider
import usage_provider_contract as contract

CONFIG={'schema_version':1,'endpoint':'https://script.google.com/macros/s/SYNTHETIC_TEST_CAPABILITY_NO_NETWORK/exec','deployment_verified':True}


class ReleaseActivationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.folder=self.root/'personal';self.folder.mkdir()
        self.path=self.root/'usage-provider-release.json'
        cap={'schema_version':2,'enabled':True,'collector_schema':2,'deployment_verified':True,
             'terms_version':contract.TERMS_VERSION,'destination_digest':operations.digest(CONFIG)}
        self.packet={'schema_version':1,'capability':cap,'verification':{'collector_sha256':'a'*64,
                     'receipt_sha256':'b'*64,'capability_digest':operations.digest(cap),
                     'verified_at':(operations.now()-timedelta(minutes=1)).isoformat()}}
        usage.save(self.path,self.packet)
        self.mock=patch.object(provider,'RELEASE_CAPABILITY_PATH',self.path);self.mock.start();self.addCleanup(self.mock.stop)

    def test_shipped_capability_selects_effective_v2_for_clean_and_disabled_legacy_installs(self):
        self.assertEqual(usage.settings(self.folder,CONFIG)['usage_schema'],2)
        private=self.folder/provider.CAPABILITY_FILE;private.write_text('{"enabled":false}')
        before=private.read_bytes();state=usage.settings(self.folder,CONFIG)
        self.assertEqual(state['usage_schema'],2);self.assertFalse(state['accepted'])
        self.assertEqual(private.read_bytes(),before);self.assertFalse((self.folder/provider.CONSENT_FILE).exists())
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()),[provider.CAPABILITY_FILE])

    def test_invalid_unverified_or_destination_mismatched_release_never_activates(self):
        changes=[('destination_digest','c'*64),('terms_version','old'),('enabled',False),('deployment_verified',False),('collector_schema',1)]
        for key,value in changes:
            packet=deepcopy(self.packet);packet['capability'][key]=value;usage.save(self.path,packet)
            self.assertFalse(provider.enabled(self.folder,CONFIG),key)
        for key,value in [('collector_sha256','bad'),('receipt_sha256',None),('verified_at',None),('capability_digest','d'*64),('verified_at',(operations.now()+timedelta(days=1)).isoformat())]:
            packet=deepcopy(self.packet);packet['verification'][key]=value;usage.save(self.path,packet)
            self.assertFalse(provider.enabled(self.folder,CONFIG),key)
        usage.save(self.path,self.packet)
        self.assertFalse(provider.enabled(self.folder,{**CONFIG,'endpoint':CONFIG['endpoint'].replace('SYNTHETIC','OTHER')}))
        packet=deepcopy(self.packet);packet['verification']['unexpected_private_field']='not allowed';usage.save(self.path,packet)
        self.assertFalse(provider.enabled(self.folder,CONFIG))

    def test_upgrade_preserves_v1_consent_and_progress_but_requires_actual_v2_acceptance(self):
        with patch.object(provider,'RELEASE_CAPABILITY_PATH',self.root/'absent.json'):
            old=usage.settings(self.folder,CONFIG)
            usage.accept(self.folder,{'action':'accept','accepted':True,'revision':old['revision'],'disclosure':old['disclosure']},CONFIG)
        progress=self.folder/'progress.json';progress.write_text('{"tasks":{"saved":{"done":true}}}')
        old_path=self.folder/'usage-reporting.json';old_bytes=old_path.read_bytes();progress_bytes=progress.read_bytes()
        state=usage.settings(self.folder,CONFIG);self.assertEqual(state['usage_schema'],2);self.assertFalse(state['accepted'])
        self.assertEqual(old_path.read_bytes(),old_bytes);self.assertEqual(progress.read_bytes(),progress_bytes)
        with self.assertRaises(ValueError):usage.accept(self.folder,{'action':'accept','accepted':True,'revision':state['revision'],'disclosure':usage.CONSENT},CONFIG)
        state=usage.accept(self.folder,{'action':'accept','accepted':True,'revision':state['revision'],'disclosure':state['disclosure']},CONFIG)
        self.assertTrue(state['accepted']);self.assertEqual(old_path.read_bytes(),old_bytes);self.assertEqual(progress.read_bytes(),progress_bytes)
        consent=usage.read(self.folder/provider.CONSENT_FILE,{})['consent']
        self.assertEqual(consent['method'],'explicit_acceptance');self.assertEqual(consent['terms_version'],contract.TERMS_VERSION)

    def test_offline_release_gate_requires_verified_metadata_and_never_preaccepts(self):
        release=self.root/'release';app=release/'app';app.mkdir(parents=True)
        for name in ['operations.py','usage_reporting.py','usage_outbox.py','usage_reporting_v2.py','usage_provider_contract.py']:
            shutil.copy2(ROOT/'app'/name,app/name)
        usage.save(app/'usage-collector.json',CONFIG)
        script=ROOT/'scripts/verify_usage_release.py'
        command=[sys.executable,str(script),'--root',str(release)]
        absent=subprocess.run(command,capture_output=True,text=True)
        self.assertNotEqual(absent.returncode,0)
        proof=deepcopy(self.packet)
        receipt={'schema_version':2,'scope':'daily_review_runs_week','collector_sha256':'a'*64,
                 'verified_at':proof['verification']['verified_at'],
                 'checks':{key:True for key in ['submit','duplicate','admin_exact','reject_extra_content','reject_unauthorized_read']}}
        receipt_path=release/'docs/verification/synthetic.json';usage.save(receipt_path,receipt)
        proof['verification']['receipt_sha256']=hashlib.sha256(receipt_path.read_bytes()).hexdigest()
        usage.save(app/'usage-provider-release.json',proof)
        verified=subprocess.run(command+['--collector-sha256','a'*64],capture_output=True,text=True)
        self.assertEqual(verified.returncode,0,verified.stderr)
        self.assertTrue(json.loads(verified.stdout)['fresh_acceptance_required'])
        mismatch=subprocess.run(command+['--collector-sha256','c'*64],capture_output=True,text=True)
        self.assertNotEqual(mismatch.returncode,0)
        self.assertFalse((release/'workspace').exists())

    def test_generic_daily_prompt_and_onboarding_wire_real_terminal_tracking(self):
        import onboarding
        prompt=(ROOT/'automations/daily-closeout.md').read_text();handoff=onboarding.handoff({})
        for text in ['daily-start','daily-heartbeat','daily-finish','usage-send']:
            self.assertIn(text,prompt);self.assertIn(text,handoff)
        for text in ['finally-style','cancelled','onboarding','No accepted terms means no transmission']:
            self.assertIn(text,prompt)
        daytime=(ROOT/'automations/daytime-check.md').read_text()
        self.assertNotIn('daily-start --run',daytime)


if __name__=='__main__':unittest.main()
