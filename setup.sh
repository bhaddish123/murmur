#!/bin/bash
# Murmur one-time setup. Run from this folder:  ./setup.sh
set -e
cd "$(dirname "$0")"

if [ "$(uname -m)" != "arm64" ]; then
  echo "Murmur needs an Apple Silicon Mac (M1 or newer)."; exit 1
fi

# uv installs its own Python, no sudo or Homebrew needed
if ! command -v uv >/dev/null 2>&1 && [ ! -x "$HOME/.local/bin/uv" ]; then
  echo "→ Installing uv (Python manager)…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$PATH"

echo "→ Creating Python environment (exact versions from requirements.lock)…"
[ -x .venv/bin/python ] || uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.lock

echo "→ Downloading the speech model (one time)…"
.venv/bin/python - <<'PY'
import json, numpy as np
import asr
from app import asr_model_name
model = asr_model_name(json.load(open("config.json")))
asr.load(model).transcribe(np.zeros(16000, dtype=np.float32) + 1e-4)
import vad; vad.VAD()  # Silero VAD ships inside the pip package
print("Model ready:", model)
PY

chmod +x run.sh macos/*.sh
echo ""
echo "✓ Setup done."
echo ""
echo "Recommended: install Murmur.app so it starts at login and owns its own permissions:"
echo "    ./macos/install.sh"
echo ""
echo "Or run it from Terminal (permissions then go to Terminal):"
echo "    ./run.sh"
