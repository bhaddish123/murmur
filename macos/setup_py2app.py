"""py2app build for a self-contained Murmur.app (guide Phase 4).

    cd ~/Downloads/Murmur && .venv/bin/python macos/setup_py2app.py py2app -d dist-py2app -b build-py2app

Settings, dictionary and history then live in ~/Library/Application Support/Murmur (see app.data_dir).
Speech models stay in the shared Hugging Face cache (~/.cache/huggingface), not in the bundle.
"""
import os
import sys

from setuptools import setup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
sys.setrecursionlimit(20000)  # modulegraph recurses deeply through PyTorch's imports

# uv's standalone Python has zlib compiled in (no zlib.so). py2app insists on copying a zlib file;
# give it an empty placeholder: the built-in module always wins at runtime.
import tempfile
import zlib
if not hasattr(zlib, "__file__") and "zlib" in sys.builtin_module_names:
    _stub = os.path.join(tempfile.mkdtemp(), "zlib.cpython-312-darwin.so")
    open(_stub, "wb").close()
    zlib.__file__ = _stub

PLIST = {
    "CFBundleName": "Murmur",
    "CFBundleDisplayName": "Murmur",
    "CFBundleIdentifier": "local.murmur.py2app",
    "CFBundleShortVersionString": "0.3",
    "CFBundleVersion": "3",
    "LSMinimumSystemVersion": "13.0",
    "LSUIElement": True,
    "NSMicrophoneUsageDescription": "Murmur listens only while you hold the dictation hotkey, and transcribes on this Mac.",
}

setup(
    app=["app.py"],
    name="Murmur",
    data_files=["config.json", "dictionary.json"],
    options={"py2app": {
        "plist": PLIST,
        # whole packages: these ship non-Python files (Metal kernels, models, dylibs, tokenizer data)
        # (mlx and tiktoken_ext are namespace packages, which py2app can't copy: build_py2app.sh adds them)
        "packages": ["mlx_whisper", "parakeet_mlx", "silero_vad", "_sounddevice_data",
                     "tiktoken", "huggingface_hub", "numpy", "torch", "rumps", "pynput"],
        "includes": ["asr", "ax", "clipboard", "cleanup", "history", "pill", "polish", "stream", "vad",
                     "sounddevice", "AppKit", "Foundation", "Quartz", "ApplicationServices"],
        "excludes": ["tkinter", "pytest", "IPython", "matplotlib", "mlx_lm", "transformers", "mlx", "tiktoken_ext"],
        "arch": "arm64",
        "semi_standalone": False,
    }},
)
