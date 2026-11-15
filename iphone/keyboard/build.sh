#!/bin/bash
# Builds the Murmur iPhone app + keyboard and installs it on your connected iPhone.
#
#   ./build.sh                 generate the Xcode project and open it (pick your team, press Run)
#   MURMUR_TEAM=ABCDE12345 ./build.sh   build and install from the command line
#
# Needs, once: Xcode from the App Store, signed in with your Apple ID (Xcode → Settings → Accounts),
# the iPhone connected by cable with Developer Mode on (Settings → Privacy & Security → Developer Mode).
set -e
cd "$(dirname "$0")"

if ! xcrun --sdk iphoneos --show-sdk-path >/dev/null 2>&1; then
  echo "Xcode with the iOS SDK isn't installed or selected."
  echo "  1. Install Xcode from the App Store (needs ~30 GB free)."
  echo "  2. sudo xcode-select -s /Applications/Xcode.app && open Xcode once to finish setup."
  exit 1
fi
command -v xcodegen >/dev/null || brew install xcodegen

export MURMUR_PREFIX="${MURMUR_PREFIX:-local.$(whoami | tr -cd '[:alnum:]').murmur}"
export MURMUR_TEAM="${MURMUR_TEAM:-}"
mkdir -p Resources
cp ../../dictionary.json Resources/dictionary.json     # your words travel with the app
./test_cleanup.sh                                       # the rules must pass before anything is built
xcodegen generate --quiet
echo "Generated Murmur.xcodeproj (bundle IDs ${MURMUR_PREFIX}.*)"

if [ -z "$MURMUR_TEAM" ]; then
  echo "Opening Xcode: select your team under Signing & Capabilities for BOTH targets, pick your iPhone, press Run."
  open Murmur.xcodeproj
  exit 0
fi

xcodebuild -project Murmur.xcodeproj -scheme Murmur -configuration Release \
  -destination 'generic/platform=iOS' -derivedDataPath build -allowProvisioningUpdates \
  DEVELOPMENT_TEAM="$MURMUR_TEAM" build | tail -3
DEVICE="$(xcrun devicectl list devices 2>/dev/null | awk '/connected/ {print $3; exit}')"
if [ -z "$DEVICE" ]; then echo "Built. Connect your iPhone (unlocked, trusted) and run again to install."; exit 0; fi
xcrun devicectl device install app --device "$DEVICE" build/Build/Products/Release-iphoneos/Murmur.app
echo "Installed. On the iPhone: open Murmur once, then follow its one-time setup."
