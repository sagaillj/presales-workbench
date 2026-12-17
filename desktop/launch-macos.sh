#!/bin/sh
set -eu
cd -- "$(dirname -- "$0")"
desktop="$(pwd -P)"
runtime="$desktop/node_modules/electron/dist/Electron.app"
cache="$desktop/node_modules/.workbench"
bundle="$cache/Workbench.app"
executable="$bundle/Contents/MacOS/Workbench"

if [ ! -x "$runtime/Contents/MacOS/Electron" ]; then
  runtime="$(/bin/sh "$desktop/install-macos-runtime.sh")"
fi

fingerprint="$({ shasum launch-macos.sh Workbench.icns package-lock.json; printf '%s\n' "$runtime"; } | shasum | cut -d ' ' -f 1)"
if [ ! -x "$executable" ] || [ "$(cat "$cache/stamp" 2>/dev/null || true)" != "$fingerprint" ]; then
  mkdir -p "$cache"
  staging="$(mktemp -d "$cache/build.XXXXXXXX")"
  trap 'rm -rf -- "$staging"' EXIT
  candidate="$staging/Workbench.app"
  /usr/bin/ditto "$runtime" "$candidate"
  contents="$candidate/Contents"
  /bin/mv "$contents/MacOS/Electron" "$contents/MacOS/Workbench"
  /bin/cp Workbench.icns "$contents/Resources/Workbench.icns"
  /usr/libexec/PlistBuddy -c 'Set :CFBundleName Workbench' \
    -c 'Set :CFBundleDisplayName Workbench' -c 'Set :CFBundleExecutable Workbench' \
    -c 'Set :CFBundleIdentifier com.presales-workbench.desktop' \
    -c 'Set :CFBundleIconFile Workbench.icns' "$contents/Info.plist"

  # The bundle starts the maintained desktop entry point even when opened from Finder.
  app_dir="$contents/Resources/app"
  mkdir "$app_dir"
  printf '%s\n' '{"name":"workbench","productName":"Workbench","main":"main.cjs"}' > "$app_dir/package.json"
  printf '%s\n' "require(require('node:path').resolve(__dirname, '../../../../../../main.cjs'));" > "$app_dir/main.cjs"

  /usr/bin/codesign --force --sign - "$candidate"
  /usr/bin/codesign --verify "$candidate"
  if [ -d "$bundle" ]; then
    /bin/mv "$bundle" "$staging/previous.app"
  fi
  if ! /bin/mv "$candidate" "$bundle"; then
    if [ -d "$staging/previous.app" ]; then
      if ! /bin/mv "$staging/previous.app" "$bundle"; then
        trap - EXIT
        echo "Workbench could not restore its previous bundle. Kept it at $staging/previous.app" >&2
      fi
    fi
    exit 1
  fi
  printf '%s\n' "$fingerprint" > "$cache/stamp"
  # A successful exec replaces this shell without running its EXIT trap.
  rm -rf -- "$staging"
  trap - EXIT
fi

if [ "${1:-}" = "--prepare-bundle" ]; then
  printf '%s\n' "$bundle"
  exit 0
fi
exec "$executable" "$@"
