#!/bin/sh
set -eu
cd -- "$(dirname -- "$0")"

version=45.7.0
case "$(/usr/bin/uname -m)" in
  arm64)
    architecture=arm64
    checksum=6ccded869a1211225ae94258a0988429fe02aedbdafd979e09fb91c9445a01b3
    ;;
  x86_64)
    architecture=x64
    checksum=1c1610dd4f2176690ad8b89a4db62f1beef155c05db372bd5c5c4493f5bc3091
    ;;
  *) echo "Unsupported macOS architecture." >&2; exit 1 ;;
esac

cache="$(pwd -P)/node_modules/.workbench"
destination="$cache/runtime-$version-$architecture"
runtime="$destination/Electron.app"
if [ -x "$runtime/Contents/MacOS/Electron" ]; then
  printf '%s\n' "$runtime"
  exit 0
fi

mkdir -p "$cache"
staging="$(mktemp -d "$cache/runtime.XXXXXXXX")"
trap 'rm -rf -- "$staging"' EXIT
archive="electron-v$version-darwin-$architecture.zip"
echo "Downloading the Workbench Desktop runtime (Electron $version)." >&2
/usr/bin/curl --fail --location --silent --show-error --retry 2 --connect-timeout 15 --max-time 180 \
  --output "$staging/$archive" "https://github.com/electron/electron/releases/download/v$version/$archive"
(cd "$staging" && printf '%s  %s\n' "$checksum" "$archive" | /usr/bin/shasum -a 256 -c - >/dev/null)
mkdir "$staging/unpacked"
/usr/bin/ditto -x -k "$staging/$archive" "$staging/unpacked"
test -x "$staging/unpacked/Electron.app/Contents/MacOS/Electron"
python3 - "$staging/unpacked" "$destination" <<'PYTHON'
import errno
import os
import sys

try:
    os.rename(sys.argv[1], sys.argv[2])
except OSError as issue:
    if issue.errno not in (errno.EEXIST, errno.ENOTEMPTY):
        raise
PYTHON
test -x "$runtime/Contents/MacOS/Electron"
printf '%s\n' "$runtime"
