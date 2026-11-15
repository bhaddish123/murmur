#!/bin/bash
# Compiles the Swift cleanup rules for the Mac and runs the shared regression cases (no Xcode needed).
set -e
cd "$(dirname "$0")"
OUT="$(mktemp -d)/cleanup_tests"
swiftc -O -parse-as-library -o "$OUT" Shared/Cleanup.swift Tests/CleanupTests.swift 2>&1 | grep -v "^$" || true
"$OUT"
