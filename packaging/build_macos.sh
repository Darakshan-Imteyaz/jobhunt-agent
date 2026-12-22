#!/usr/bin/env bash
# Build "JobHunt Agent.app" and a .dmg on macOS. Requires Python 3.10+ and Node 18+.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3}

[ -d backend/.venv ] || "$PY" -m venv backend/.venv
source backend/.venv/bin/activate
pip install -q --upgrade pip
pip install -q -e "backend[dev]" pillow

npm ci || npm install
npm run build
python packaging/make_icons.py
(cd backend && python -m pytest -q)

rm -rf build dist
pyinstaller packaging/jobagent.spec --noconfirm --distpath dist --workpath build

APP="dist/JobHunt Agent.app"
# Ad-hoc signature so Gatekeeper treats the bundle consistently (not notarised: see docs/SETUP.md)
codesign --force --deep --sign - "$APP" || true

STAGE=$(mktemp -d)
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
# Version-independent asset name so ".../releases/latest/download/<name>" links never change.
DMG="dist/JobHuntAgent-macOS-$(uname -m).dmg"
hdiutil create -volname "JobHunt Agent" -srcfolder "$STAGE" -ov -format UDZO "$DMG"
rm -rf "$STAGE"
echo "Built: $DMG"
