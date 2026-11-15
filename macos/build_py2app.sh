#!/bin/bash
# Self-contained Murmur.app via py2app (guide Phase 4) → dist-py2app/Murmur.app
set -e
cd "$(dirname "$0")/.."
SITE=".venv/lib/python3.12/site-packages"
rm -rf build-py2app dist-py2app
.venv/bin/python macos/setup_py2app.py py2app -d dist-py2app -b build-py2app
LIB="dist-py2app/Murmur.app/Contents/Resources/lib/python3.12"
# namespace packages py2app can't collect: copy them in whole (Metal kernels and dylibs included)
for pkg in mlx tiktoken_ext; do rm -rf "$LIB/$pkg"; cp -R "$SITE/$pkg" "$LIB/$pkg"; done
find "$LIB" -name "__pycache__" -type d -prune -exec rm -rf {} +
codesign --force --deep --sign - --identifier local.murmur.py2app dist-py2app/Murmur.app
du -sh dist-py2app/Murmur.app
