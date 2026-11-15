#!/bin/bash
# Rebuild iphone/Murmur.shortcut from the current dictionary.json, signed for import on iPhone.
# AirDrop it to the phone (or open it from Files/iCloud) and tap "Add Shortcut".
set -e
cd "$(dirname "$0")"
TMP="$(mktemp -d)"
python3 make_shortcut.py "$TMP/Murmur.shortcut"
shortcuts sign --mode anyone --input "$TMP/Murmur.shortcut" --output Murmur.shortcut
echo "Built $(pwd)/Murmur.shortcut"
