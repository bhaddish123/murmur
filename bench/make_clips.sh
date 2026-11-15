#!/bin/bash
# Regenerates the benchmark clips with macOS's built-in `say` (local, free).
# Texts must match clips/references.json.
set -e
cd "$(dirname "$0")/clips"
fmt=--data-format=LEI16@16000
python3 - "$fmt" <<'PY'
import json, subprocess, sys
for name, text in json.load(open("references.json")).items():
    subprocess.run(["say", "-o", f"{name}.wav", sys.argv[1], text], check=True)
    print("wrote", name + ".wav")
PY
