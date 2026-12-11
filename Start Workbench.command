#!/bin/sh
cd -- "$(dirname -- "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
  if [ -f desktop/main.cjs ] && [ "${1:-}" != "--browser" ]; then
    if [ -x desktop/node_modules/.bin/electron ] && [ -f desktop/node_modules/electron/path.txt ]; then
      exec desktop/node_modules/.bin/electron desktop
    fi
    if command -v npm >/dev/null 2>&1; then
      if npm ci --prefix desktop && desktop/node_modules/.bin/install-electron; then
        exec desktop/node_modules/.bin/electron desktop
      fi
    fi
    echo "Workbench Desktop needs Node.js and Electron. Opening the browser version."
  fi
  exec python3 workbench.py serve --open
fi
echo "Python 3.10+ is needed. Open this folder in your assistant and ask it to run the starter kit."
read -r answer
