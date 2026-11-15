#!/bin/bash
# Builds dist/Murmur.app: a tiny native launcher + Info.plist around this project's venv.
# Rebuild only if you move the project folder (the path is baked in). Rebuilding changes the
# ad-hoc signature, so macOS may ask for the permissions again.
set -e
cd "$(dirname "$0")/.."
HOME_DIR="$(pwd)"
APP="dist/Murmur.app"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Murmur</string>
  <key>CFBundleDisplayName</key><string>Murmur</string>
  <key>CFBundleIdentifier</key><string>local.murmur.app</string>
  <key>CFBundleExecutable</key><string>Murmur</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.2</string>
  <key>CFBundleVersion</key><string>2</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSUIElement</key><true/>
  <key>NSMicrophoneUsageDescription</key><string>Murmur listens only while you hold the dictation hotkey, and transcribes on this Mac.</string>
</dict></plist>
PLIST
clang -O2 -Wall -o "$APP/Contents/MacOS/Murmur" macos/launcher.c -DMURMUR_HOME="\"$HOME_DIR\""
codesign --force --sign - --identifier local.murmur.app "$APP" >/dev/null 2>&1
echo "Built $HOME_DIR/$APP"
