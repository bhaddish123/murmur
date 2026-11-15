#!/bin/bash
# Start Murmur. The 🎙 icon appears in your menu bar.
cd "$(dirname "$0")"
exec .venv/bin/python app.py
