#!/bin/bash
# The nightly review is now started by Murmur itself (Settings → Nightly review by Claude; hour:
# "nightly_hour" in config.json). A launchd job can't read ~/Downloads under macOS privacy rules.
# This script only removes the old LaunchAgent if it's still installed.
launchctl bootout "gui/$(id -u)/local.murmur.nightly" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/local.murmur.nightly.plist"
echo "Old nightly LaunchAgent removed (if present). The review now runs from Murmur."
