# Murmur

Hold **Left Control**, talk, let go. The cleaned-up text appears wherever your cursor is.
Everything runs on your Mac. No account, no API key, no cost.

## Results & Testing

- Cut response latency from 1.58 s to 0.45 s (72%) by profiling first (speech recognition was 97% of latency), swapping to a faster model (NVIDIA Parakeet / Apple MLX), and transcribing during natural pauses — $0 cost, 100% local on macOS.
- Grew the automated test suite from 0 to 949 tests (pytest); fixed 9 daily-use bugs, each backed by a regression test.

## Setup (once)

```bash
cd ~/Downloads/Murmur      # or wherever this folder lives
./setup.sh                 # Python env from requirements.lock + speech model download
./macos/install.sh         # Murmur.app in ~/Applications, starts at login
```

`install.sh` opens System Settings. Turn on **Murmur** under **Accessibility** and **Input
Monitoring**, and allow the **Microphone** prompt. Then quit Murmur from the menu bar and reopen
it from ~/Applications once. You'll hear a pop and see 🎙 in the menu bar when it's ready.

Prefer Terminal? `./run.sh` still works. Permissions then belong to Terminal instead.
Only one copy runs at a time. Undo the app install with `./macos/uninstall.sh`.

If you move this folder, run `./macos/install.sh` again (the app remembers the folder's path).

**Self-contained alternative (py2app):** `./macos/install.sh --py2app` builds a ~1 GB Murmur.app that
carries its own Python and libraries (3 min build). Its settings, dictionary and history live in
`~/Library/Application Support/Murmur` instead of this folder, and macOS asks for the permissions again.
Check a build without any permissions: `dist-py2app/Murmur.app/Contents/MacOS/Murmur --selftest path/to/clip.wav`.

## Using it

| You do | It does |
|---|---|
| Hold Left Control, talk, release | Types the text into the current app |
| Press any other key while holding Control (e.g. Esc, or a Ctrl shortcut) | Cancels: nothing is typed |
| Say "new line" / "new paragraph" | Line or paragraph break |
| Say "bullet point" before each item | A `- ` list |
| Say "all caps" before a word | THAT word in capitals |
| Say only "period" / "comma" / "question mark" | Just that punctuation mark |
| Say "scratch that" | Deletes the sentence before it |
| "um", "uh", stutters ("the the") | Removed (real doubles like "that that" are kept) |

A small pill near your cursor shows the mic level and a timer while you talk.
Menu bar icon: 🎙 ready · 🔴 recording · ⏳ working.

**It reads the text around your cursor** (via Accessibility, never stored) so that mid-sentence
insertions aren't capitalized, a space is added when needed, and lists continue as lists.

**Your words:** menu bar → *Edit dictionary…*
- `words`: names and jargon to spell right. They bias the speech model's decoding directly.
- `replace`: phrase → text. `"insert my email"` is already set up as a snippet.

## Settings (menu bar → Settings…, saved to `config.json`)

| Setting | Default | Notes |
|---|---|---|
| Hotkey | Left Control | Also Right Option, Right Command, Right Control, F13, or **Fn / 🌐 Globe** (first set System Settings → Keyboard → "Press 🌐 key to" → Do Nothing) |
| Speech model | Parakeet (`mlx-community/parakeet-tdt-0.6b-v2`) | ~4× faster than Whisper turbo; English only. Pick Whisper turbo for other languages |
| Polish with local AI | off | In-process `mlx-lm` model (`polish_model`, Llama 3.2 1B 4-bit, ~0.7 GB download on first use). Casual in Messages/Slack/Discord/WhatsApp, professional elsewhere, never in code editors/terminals. Hard 400 ms budget (`polish_budget_ms`); if it can't finish, you get the rule-based text. **On an M2 it never finishes in budget and the 1B model doesn't follow instructions well (see BENCHMARKS.md), so leave it off for now** |
| Use text around the cursor | on | |
| Floating recording pill | on | |
| Keep mic warm | on | Keeps a 0.3 s buffer so your first syllable isn't clipped. The orange mic dot stays on while Murmur runs, but nothing is kept beyond that 0.3 s until you hold the key. Turned off automatically when the default mic is Bluetooth (AirPods etc.), because an open Bluetooth mic drops your headphones to call-quality audio |
| Learn from my corrections | off | When you fix a name right after a dictation ("Barekit" → "Bereket"), the menu offers to add it to your dictionary. Only that span of the field is read, and only for 30 s |
| Remove restarts and fillers | off | Runs the [Clausa](https://huggingface.co/oldriku/Clausa) disfluency detector before cleanup: "I measured the audited the code" → "I audited the code", and most filler "like" / "you know". It only deletes words, never adds them. It skips dictations under 6 words and refuses to remove more than a third of one. ~26 ms on the GPU, ~1.1 GB download on first use, ~1 GB RAM. Non-commercial license. Not included in the py2app build |
| Keep history | 7 days | `history.jsonl`: text and timings only, never audio, readable only by you (mode 600). *Off* stops logging |

Other `config.json` keys: `streaming` (transcribe while you talk, default on), `restore_clipboard`
(default on), `ax_fallback` (insert via Accessibility if a paste doesn't land, default on), `preroll_s`.

## How it works

Key down → warm mic + 0.3 s pre-roll → chunks transcribed **while you talk**, cut only in pauses
(Silero VAD) → key up → only the last chunk is left → silence and Whisper-style hallucinations
dropped → rule cleanup → optional local AI polish → fitted to the cursor's context → pasted. Your whole
clipboard (images and files included) is snapshotted first and put back once the paste lands.

Speed and accuracy numbers: `BENCHMARKS.md` (re-run with `.venv/bin/python bench.py`).
Tests: `.venv/bin/python -m pytest` (install `requirements-dev.txt` first).

## Checking quality (the guide's manual tests)

Dictate normally, then run `.venv/bin/python review.py` (last 20) to get a checklist in `checks/`
listing each dictation, with a column to fill in the fixes it needed. Pass marks: no clipped first
word in 20 tries (Phase 2), at most 1 fix across 20 dictations in Slack, Gmail, VS Code, Notes and
Messages (Phase 3). For the speed target, close heavy apps and run `.venv/bin/python bench.py`.

## Nightly review (Claude fixes what your dictations reveal)

Every night at 3 AM (or at the next wake), Murmur starts `macos/nightly.sh`, which writes `reports/YYYY-MM-DD.md` with
the day's dictations and likely problems, then has Claude Code fix what a rule or dictionary entry can
fix. It may edit only `cleanup.py`, `dictionary.json` and `tests/`, at most 3 changes a night, each with
a test from your real sentence. The script then runs the full test suite itself: pass → one git commit
and Murmur restarts; fail → everything from that night is rolled back. A notification tells you which.

- What happened: the end of `reports/<date>.md`, or `git log`. Undo a night: `git revert <commit>`.
- Your dictated text from that day is sent to Anthropic for the review (it uses your Claude plan).
- Turn it off: Settings → Nightly review by Claude. Change the hour: `"nightly_hour"` in `config.json`.
- It runs from Murmur because macOS won't let a background system job read `~/Downloads`. Murmur must be running.
- `history.jsonl`, `reports/` and `checks/` are never committed.

## Troubleshooting

- **Nothing types:** Accessibility or Input Monitoring is off for Murmur (or Terminal, if you use
  `./run.sh`). Turn it off and on again, then quit and reopen Murmur.
- **🔴 never shows:** the hotkey isn't being seen. Same fix as above.
- **Silent / empty text:** Microphone permission. System Settings → Privacy & Security → Microphone.
- **Logs** for the app: `~/Library/Logs/Murmur.log`.

iPhone: see `IPHONE.md` for a free Shortcut that does the same clean-up.
