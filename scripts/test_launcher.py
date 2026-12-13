"""Offline launcher regression tests. Only temporary workspaces and loopback ports."""
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('workbench', ROOT/'workbench.py')
wb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wb)


class BrowserLaunchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)/'sample workspace'
        self.root.mkdir()
        shutil.copy2(ROOT/'profile.example.json', self.root)
        (self.root/'examples').mkdir()
        shutil.copy2(ROOT/'examples/demo-state.json', self.root/'examples')
        self.server = wb.ThreadingHTTPServer(('127.0.0.1', 0), wb.Handler)
        self.addCleanup(self.server.server_close)
        self.port = self.server.server_port
        self.server.store = wb.Store(self.root, 'demo')
        wb.publish_launcher(self.server)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def launch(self, root, *, reuse):
        argv = ['workbench.py', 'serve', '--port', str(self.port), '--mode', 'demo', '--open']
        with patch.object(sys, 'argv', argv), patch.object(wb, 'ROOT', root), \
             patch.object(wb, 'Store', return_value=self.server.store), patch.object(wb.webbrowser, 'open') as browser:
            if reuse:
                wb.main()
                browser.assert_called_once_with(f'http://127.0.0.1:{self.port}/?mode=demo')
            else:
                with self.assertRaisesRegex(SystemExit, 'in use'):
                    wb.main()
                browser.assert_not_called()

    def test_busy_port_reuses_only_current_server(self):
        self.launch(self.root, reuse=True)
        self.assertFalse(wb.same_server(self.root, self.port, 'personal'))
        # A copied workspace must not redirect users back to its source.
        copy = self.root.parent/'copy'
        shutil.copytree(self.root, copy)
        self.launch(copy, reuse=False)
        self.launch(self.root, reuse=True)

    def test_stale_or_missing_marker_does_not_open_a_browser(self):
        marker = self.root/'workspace/.app-instance.json'
        for content in ['"another session"', 'invalid', '{}']:
            marker.write_text(content)
            self.launch(self.root, reuse=False)
        marker.unlink()
        self.launch(self.root, reuse=False)

    def test_server_without_a_writable_marker_cannot_reuse_stale_proof(self):
        with patch.object(wb, 'atomic_json', side_effect=PermissionError()):
            wb.publish_launcher(self.server)
        self.launch(self.root, reuse=False)


@unittest.skipUnless(sys.platform == 'darwin', 'macOS app bundle')
class BundleBuildTests(unittest.TestCase):
    def test_rebuild_exec_cleans_old_bundle_and_failed_swap_restores_it(self):
        with tempfile.TemporaryDirectory() as temp:
            desktop = Path(temp)/'desktop space'
            desktop.mkdir()
            for name in ('package-lock.json', 'Workbench.icns'):
                shutil.copy2(ROOT/'desktop'/name, desktop/name)
            build = desktop/'launch-macos.sh'
            script = (ROOT/'desktop/launch-macos.sh').read_text()
            script = script.replace('/usr/bin/codesign', '/usr/bin/true').replace('/usr/libexec/PlistBuddy', '/usr/bin/true')
            build.write_text(script)
            contents = desktop/'node_modules/electron/dist/Electron.app/Contents'
            (contents/'Resources').mkdir(parents=True)
            (contents/'MacOS').mkdir()
            stub = contents/'MacOS/Electron'
            cache = desktop/'node_modules/.workbench'
            installed = cache/'Workbench.app/Contents/MacOS/Workbench'
            for version in ('first', 'second'):
                stub.write_text('#!/bin/sh\necho '+version+'\n')
                stub.chmod(0o755)
                (desktop/'Workbench.icns').write_text(version)
                result = subprocess.run(['/bin/sh', str(build)], text=True, capture_output=True, check=True)
                self.assertEqual(result.stdout.strip(), version)
                self.assertEqual(list(cache.glob('build.*')), [])
            build.write_text(script.replace('/bin/mv "$candidate" "$bundle"', '/usr/bin/false'))
            self.assertNotEqual(subprocess.run(['/bin/sh', str(build)]).returncode, 0)
            self.assertEqual(installed.read_bytes(), stub.read_bytes())
            self.assertEqual(list(cache.glob('build.*')), [])


if __name__ == '__main__':
    unittest.main()
