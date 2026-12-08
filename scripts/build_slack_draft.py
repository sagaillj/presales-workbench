#!/usr/bin/env python3
"""Build the local macOS Slack composer helper. Leaves Accessibility settings alone."""
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'app/WorkbenchSlackDraft.swift'
RUNTIME = ROOT / 'workspace/personal/runtime'
APP_NAME = 'Workbench Slack Draft.app'


def main():
    RUNTIME.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=RUNTIME) as tmp:
        app = Path(tmp) / APP_NAME
        contents = app / 'Contents'
        binary = contents / 'MacOS/WorkbenchSlackDraft'
        binary.parent.mkdir(parents=True)
        (contents / 'Info.plist').write_bytes(plistlib.dumps({
            'CFBundleExecutable': binary.name,
            'CFBundleIdentifier': 'local.workbench.slack-draft',
            'CFBundleName': 'Workbench Slack Draft',
            'CFBundlePackageType': 'APPL',
            'CFBundleVersion': '1',
            'LSUIElement': True,
        }))
        subprocess.run(['/usr/bin/swiftc', '-swift-version', '5', '-module-cache-path', tmp,
                        str(SOURCE), '-o', str(binary)], check=True)
        subprocess.run(['/usr/bin/codesign', '--sign', '-', str(app)], check=True)
        target = RUNTIME / APP_NAME
        if target.exists():
            raise SystemExit(f'Existing helper preserved at {target}. Check its access before replacing it.')
        shutil.move(str(app), target)
    binary = target / 'Contents/MacOS/WorkbenchSlackDraft'
    print(target)
    subprocess.run([str(binary), '--check'], check=True)


if __name__ == '__main__':
    main()
