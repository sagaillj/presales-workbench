#!/bin/sh
cd -- "$(dirname -- "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
  if [ -f desktop/main.cjs ] && [ "${1:-}" != "--browser" ]; then
    if [ ! -x desktop/node_modules/electron/dist/Electron.app/Contents/MacOS/Electron ] &&
       command -v npm >/dev/null 2>&1; then
      npm ci --prefix desktop && desktop/node_modules/.bin/install-electron
    fi
    if [ -f desktop/launch-macos.sh ] && /bin/sh desktop/launch-macos.sh; then
      exit 0
    fi
    echo "Workbench Desktop couldn't start. Opening Workbench in your browser."
  fi
  exec python3 workbench.py serve --open
fi
echo "Python 3.10+ is needed. Open this folder in your assistant and ask it to run the starter kit."
read -r answer
