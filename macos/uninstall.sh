#!/bin/bash
# Stops Murmur.app, removes it from login, deletes ~/Applications/Murmur.app. Project folder is untouched.
launchctl bootout "gui/$(id -u)/local.murmur.app" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/local.murmur.app.plist"
pkill -x Murmur 2>/dev/null || true
rm -rf "$HOME/Applications/Murmur.app"
echo "Murmur.app removed. You can still run ./run.sh from Terminal."
