#!/bin/bash
# Installs Murmur.app to ~/Applications and starts it at login (LaunchAgent). Undo: macos/uninstall.sh
#   ./macos/install.sh            launcher app: small, runs this folder's Python (settings live here)
#   ./macos/install.sh --py2app   self-contained app (~1 GB, settings in ~/Library/Application Support/Murmur)
set -e
cd "$(dirname "$0")/.."
if [ "$1" = "--py2app" ]; then
  ./macos/build_py2app.sh
  rm -rf build-py2app
  SRC=dist-py2app/Murmur.app
else
  ./macos/make_app.sh
  SRC=dist/Murmur.app
fi
mkdir -p "$HOME/Applications" "$HOME/Library/LaunchAgents"
# stop a copy started from Terminal (its PID is in the single-instance lock file)
LOCK="$HOME/Library/Application Support/Murmur/.murmur.lock"
if [ -s "$LOCK" ]; then kill "$(cat "$LOCK")" 2>/dev/null || true; fi
rm -rf "$HOME/Applications/Murmur.app"
cp -R "$SRC" "$HOME/Applications/Murmur.app"
PLIST="$HOME/Library/LaunchAgents/local.murmur.app.plist"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>local.murmur.app</string>
  <key>ProgramArguments</key><array>
    <string>/usr/bin/open</string><string>-a</string><string>$HOME/Applications/Murmur.app</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>LimitLoadToSessionType</key><string>Aqua</string>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/local.murmur.app" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo ""
echo "✓ Murmur.app installed and starting (it will also start at every login)."
echo "  macOS will ask for Microphone. Then turn on *Murmur* (not Terminal) under:"
echo "  System Settings → Privacy & Security → Accessibility, and → Input Monitoring."
echo "  Quit and reopen Murmur from the menu bar after granting them. Logs: ~/Library/Logs/Murmur.log"
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
sleep 1
open "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent"
