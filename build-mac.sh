#!/bin/bash
# LocWarp, one-shot macOS build: backend + app + DMG, for the CPU of this Mac.
# Prereqs: Python 3.13 (python.org or `brew install python@3.13`), Node.js 20+.
# No Apple developer account needed: the app is signed ad hoc.
set -euo pipefail
cd "$(dirname "$0")"
ROOT=$PWD

[ "$(uname)" = Darwin ] || { echo "Run this on a Mac."; exit 1; }
for tool in python3.13 npm; do
  command -v "$tool" >/dev/null || { echo "$tool not found, see the prereqs in $0"; exit 1; }
done

echo "== [1/3] Backend (PyInstaller)"
python3.13 -m venv build-py/venv
build-py/venv/bin/pip install -q -r backend/requirements-mac.txt
cd "$ROOT/backend"
"$ROOT/build-py/venv/bin/python" -m PyInstaller locwarp-backend.spec --noconfirm \
  --distpath "$ROOT/dist-py" --workpath "$ROOT/build-py/backend"

echo "== [2/3] Frontend (Vite)"
cd "$ROOT/frontend"
npm ci --no-audit --no-fund
npm run build

echo "== [3/3] App and DMG (electron-builder)"
rm -rf release
npm run dist:mac

echo "== Done:"
ls -lh "$ROOT"/frontend/release/*.dmg
