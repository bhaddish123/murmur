#!/bin/bash
# Murmur nightly review: today's dictations → Claude Code fixes what rules can fix → verified or rolled back.
# Run by the LaunchAgent local.murmur.nightly (macos/install_nightly.sh). Safe to run by hand too.
# Every run: reports/YYYY-MM-DD.md (report + Claude's summary + outcome), one git commit if anything changed.
set -u
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
DAY="$(date +%Y-%m-%d)"
LOG="reports/$DAY.md"
note() { printf '\n%s\n' "$*" >> "$LOG"; }
notify() { osascript -e "display notification \"$1\" with title \"Murmur nightly review\"" >/dev/null 2>&1 || true; }

# only dictations made with the current rules: older ones show bugs that are already fixed
SINCE="$(git log -1 --format=%cI -- cleanup.py dictionary.json asr.py stream.py vad.py app.py 2>/dev/null)"
REPORT="$(.venv/bin/python daily_report.py ${SINCE:+--since "$SINCE"})"
if [ -z "$REPORT" ]; then echo "No dictations in the last 24 h; nothing to review."; exit 0; fi

# Snapshot first, so tonight's changes (and only tonight's) can be rolled back.
if [ -n "$(git status --porcelain)" ]; then
  git add -A && git commit -q -m "Snapshot before nightly review $DAY" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
fi
BASE="$(git rev-parse HEAD)"

PROMPT="$(sed "s|{REPORT}|$REPORT|" macos/nightly_prompt.md)"
SUMMARY="$(claude -p "$PROMPT" \
  --allowedTools "Read" "Glob" "Grep" "Edit(cleanup.py)" "Edit(dictionary.json)" "Edit(tests/**)" \
                 "Bash(.venv/bin/python -m pytest:*)" \
  --disallowedTools "WebFetch" "WebSearch" "Bash(git:*)" "Bash(curl:*)" \
  2>&1)"
note "---" "## Nightly review ($(date +%H:%M))" "$SUMMARY"

CHANGED="$(git status --porcelain)"
if [ -z "$CHANGED" ]; then
  note "**Outcome:** no changes."
  notify "Reviewed today's dictations: no changes needed."
  exit 0
fi

# Anything outside the allowed files is reverted, whatever happened.
BAD="$(git status --porcelain | awk '{print $2}' | grep -v -E '^(cleanup\.py|dictionary\.json|tests/)' || true)"
if [ -n "$BAD" ]; then
  git reset -q --hard "$BASE"; git clean -fdq -- tests
  note "**Outcome:** ROLLED BACK. Edited files outside the allowed list: $BAD"
  notify "Rolled back tonight's changes (touched files it shouldn't)."
  exit 1
fi

# Independent check: the full suite (minus the real-clipboard test, which would touch the clipboard).
if TESTS="$(.venv/bin/python -m pytest -q -p no:warnings -m 'not clipboard' 2>&1)"; then
  git add -A && git commit -q -m "Nightly review $DAY" -m "$(echo "$SUMMARY" | head -20)" \
    -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
  note "**Outcome:** committed $(git rev-parse --short HEAD). $(echo "$TESTS" | tail -1)" \
       "Undo: git revert $(git rev-parse --short HEAD)"
  # cleanup.py is loaded at startup: restart Murmur so tonight's rules take effect
  if echo "$CHANGED" | grep -q "cleanup.py" && pgrep -x Murmur >/dev/null; then
    pkill -x Murmur
    for _ in $(seq 1 60); do pgrep -f "Murmur/app.py" >/dev/null || break; sleep 1; done
    open -a "$HOME/Applications/Murmur.app" || true
  fi
  notify "Applied fixes from today's dictations. See reports/$DAY.md"
else
  git reset -q --hard "$BASE"; git clean -fdq -- tests
  note "**Outcome:** ROLLED BACK, tests failed:" "$(echo "$TESTS" | tail -15)"
  notify "Rolled back tonight's changes (tests failed)."
  exit 1
fi
