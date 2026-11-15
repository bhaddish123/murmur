# Murmur — Upgrade Guide for Claude Code

> Put this file in the root of the Murmur project and tell Claude Code:
> **"Read MURMUR_UPGRADE_GUIDE.md, audit the project against it, then execute the upgrade plan phase by phase. Stop after each phase so I can test."**

---

## 1. What Murmur is

A personal, free, fully local Wispr Flow–style dictation tool for **one user on one Apple Silicon MacBook Air**.
Hold a hotkey, talk, release; cleaned-up text is inserted wherever the cursor is, in any app.

**Hard constraints (do not violate):**
- **$0 to run.** No paid APIs, no subscriptions, no accounts. Local models only.
- **Personal use only.** Not for the App Store; no notarization or distribution work needed.
- **macOS, Apple Silicon (arm64).**
- **Hotkey: hold Left Control** (`"hotkey": "ctrl"` in `config.json`). Pressing another key while Control is held must cancel dictation so normal Ctrl shortcuts still work.
- Keep it simple enough for one person to maintain.

## 2. Current state (v0.1 — working)

| File | Role |
|---|---|
| `app.py` | Menu-bar app (`rumps`), hotkey listener (`pynput`), recorder (`sounddevice`), transcription (`mlx-whisper`), paste via clipboard + simulated ⌘V, history log |
| `cleanup.py` | Pure functions: filler removal, "scratch that", "new line"/"new paragraph", dictionary replacements, capitalization; optional Ollama polish with per-app tone |
| `config.json` | hotkey, model (`mlx-community/whisper-large-v3-turbo`), language, `llm_cleanup`, `ollama_model`, `restore_clipboard` |
| `dictionary.json` | `words` (spelling hints passed as Whisper `initial_prompt`) and `replace` (phrase → text snippets) |
| `setup.sh` / `run.sh` | `uv`-managed Python 3.12 venv, model pre-download, opens permission panes |
| `history.jsonl` | Every dictation: time, app, audio length, latency, raw, cleaned |

**Pipeline today:** key down → open mic stream → record → key up → close stream → transcribe whole clip → rule cleanup → (optional) Ollama → clipboard paste → restore clipboard.

It runs from Terminal, so macOS permissions (Microphone, Accessibility, Input Monitoring) are granted to **Terminal**, not to Murmur.

## 3. The bar to hit (what makes Wispr Flow feel good)

Wispr Flow's published numbers and design principles, used here as targets:

- **Latency:** under **700 ms end-to-end at P99**, with the LLM cleanup producing 100+ tokens in under 250 ms. (Baseten case study.) → **Murmur target: ≤ 700 ms from key release to text appearing, for a 10-second utterance.**
- **"Zero-edit" dictation, not transcription:** the goal is text the user doesn't need to fix: formatted, filler-free, matched to the app and context.
- **Context-aware + personalized recognition:** names, jargon and the user's own phrasing come out right. (Wispr CTO, "Technical challenges behind Flow.")
- **A layer across every app**, not a feature inside one. Insertion must work in browsers, Electron apps (Slack, VS Code, Discord), native apps and terminals.

## 4. Known weaknesses to fix (audit findings)

Ordered by impact. Verify each against the code before changing it.

1. **Latency is serial.** Nothing is transcribed until the key is released. → Stream or chunk audio to the model *while* the user is talking, so only the final chunk is left after release.
2. **First syllable gets clipped.** The mic stream opens on key-down (~100–200 ms startup). → Keep a warm stream with a short **pre-roll ring buffer** (~300 ms), only while the app runs; prepend it on key-down.
3. **Silence hallucinations.** Whisper can emit "Thank you." / "you" on silence or very short clips. → Add VAD (e.g. Silero VAD or `webrtcvad`) to trim leading/trailing silence and drop clips with no speech; filter known hallucination strings.
4. **Clipboard handling loses non-text data.** `pbpaste`/`pbcopy` only round-trips text; an image or file on the clipboard is destroyed. → Use `NSPasteboard` directly: snapshot all types, use `changeCount` to detect interference, restore all items after paste.
5. **Paste timing race.** Fixed `sleep(0.35)` before restoring the clipboard can be too short in slow apps or needlessly slow in fast ones. → Restore after the target app has consumed the paste (poll `changeCount` / short adaptive wait), and fall back to Accessibility API insertion (`AXUIElement` set selected text) where supported.
6. **Permissions are tied to Terminal; must be launched manually.** → Package as a real `.app` (py2app, or a Swift rewrite, see Phase 4) and add a **LaunchAgent** so it starts at login.
7. **LLM polish is slow and external.** Ollama is a separate server + HTTP hop. → Evaluate in-process **`mlx-lm`** with a small instruct model (≈1–3B, 4-bit) kept warm; hard timeout; always fall back to rule-based text.
8. **Context is only the app name.** → Optionally read the focused text field's surrounding text / selected text via Accessibility to improve formatting and continuation (e.g., don't capitalize mid-sentence insertions; match list formatting).
9. **Dictionary is manual.** → "Learn from corrections": when the user edits pasted text shortly after, offer to add the word to `dictionary.json` (opt-in, local).
10. **Privacy/security of history.** `history.jsonl` stores every dictation in plaintext forever. → Add retention (e.g., 7 days), an off switch, and file permissions `600`. Never log audio. Pin dependency versions in a lockfile.
11. **No tests beyond manual.** → `pytest` suite for `cleanup.py` (see §7) and a latency benchmark script.

## 5. Upgrade plan (execute in order, stop after each phase)

### Phase 1 — Measure (do first, change nothing else)
- Add timing around each stage: key-up → audio ready → ASR done → cleanup done → paste done. Log to `history.jsonl`.
- Add `bench.py`: runs the pipeline on 3 bundled WAV clips (3 s / 10 s / 30 s), prints per-stage latency, P50/P95.
- Add `tests/test_cleanup.py` covering every rule in §7.
- **Exit criteria:** baseline numbers recorded in `BENCHMARKS.md`.

### Phase 2 — Speed (target ≤ 700 ms after release)
- Pre-roll ring buffer + warm mic stream (fixes clipping).
- VAD trimming + hallucination filter.
- Chunked/streaming transcription during speech; only finalize the tail on release.
- Compare ASR models on the bench: `whisper-large-v3-turbo` (current), a distil-Whisper MLX variant, and NVIDIA Parakeet via `parakeet-mlx` (English only, very fast). Pick the best accuracy-per-ms; make it a config option.
- **Exit criteria:** P95 ≤ 700 ms on the 10 s clip; no clipped first words in 20 manual tries.

### Phase 3 — Quality ("zero-edit")
- Replace `pbcopy` with `NSPasteboard` full snapshot/restore; adaptive paste timing; AX insertion fallback.
- In-process `mlx-lm` polish with per-app tone (casual: Messages/Slack/Discord/WhatsApp; exact: VS Code/Cursor/Terminal/Xcode; professional: everything else). 400 ms hard budget; on timeout use rule-based output.
- Spoken commands: keep existing; add "period/comma/question mark" only when spoken alone, and "all caps", "bullet point".
- Optional AX context read (surrounding text) for smarter capitalization/spacing.
- **Exit criteria:** 20 real dictations across Slack, Gmail (Chrome), VS Code, Notes, Messages need ≤ 1 manual fix total.

### Phase 4 — Feel like a product
- Package as `Murmur.app` (py2app) **or** port the shell to Swift (menu bar, `CGEventTap` hotkey, `AVAudioEngine`, `NSPasteboard`) calling the Python/MLX core over a local socket. Only do the Swift port if py2app packaging proves unreliable.
- LaunchAgent for start-at-login; permissions granted to Murmur.app itself.
- Small floating recording pill near the cursor (waveform + timer), Escape to cancel.
- Settings window: hotkey, model, polish on/off, history retention.
- Optional: support the Fn/Globe key (needs `CGEventTap` on `flagsChanged`; `pynput` cannot see it).

### Phase 5 — iPhone (later, separate project)
- v1: an Apple Shortcut (Action Button / Back Tap) → Dictate Text → on-device cleanup → copy to clipboard. $0, never expires.
- v2 (optional): custom keyboard + container app that does the mic hand-off, sideloaded with a free Apple ID (7-day re-sign).

## 6. Reference material

**How Wispr Flow works**
- Technical challenges behind Flow (Wispr CTO): https://wisprflow.ai/post/technical-challenges
- Baseten × Wispr Flow case study (latency budget, fine-tuned Llama cleanup): https://baseten.co/customers/wispr-flow
- Designing a natural and useful voice interface (Wispr): https://wisprflow.ai/post/designing-a-natural-and-useful-voice-interface
- Interview: "Full Tutorial: How to Use Voice AI to Work and Code 10x Faster | Tanay Kothari" (Behind the Craft, Peter Yang); search the title on YouTube.

**Open-source implementations to study (read their code, don't copy wholesale)**
- Blurt (AssemblyAI, MIT, Apple Silicon): closest to Wispr's cleanup pass: https://github.com/AssemblyAI/blurt
- Handy (MIT, macOS/Windows/Linux, fully local): https://github.com/cjpais/handy
- VoiceInk (GPLv3, macOS, local): study architecture only; GPL code must not be pasted into Murmur unless Murmur also becomes GPL.
- OpenWhispr (Swift, hold-Fn, on-device): https://github.com/MrPrinceRawat/OpenWhispr
- Overview of alternatives: https://www.assemblyai.com/blog/best-wispr-flow-alternatives

When studying these, look specifically at: hotkey capture (CGEventTap/Fn), audio pre-roll + VAD, streaming ASR, text insertion strategy (clipboard vs AX vs keystrokes), and how they keep models warm.

## 7. Behaviors that must keep working (regression tests)

| Input (raw ASR) | Expected output |
|---|---|
| `um so I was thinking uh we should push the the fix today` | `So I was thinking we should push the fix today` |
| `Send it to Everett. Actually, scratch that, send it to Andrew.` | `Send it to Andrew.` |
| `Meet at five. Scratch that. Meet at six.` | `Meet at six.` |
| `first point new line second point new paragraph third point` | `First point\nSecond point\n\nThird point` |
| `I work in app sec and push to get hub.` | `I work in AppSec and push to GitHub.` |
| `Email me. insert my email` | email snippet inserted, **not** capitalized |
| Ctrl held + another key | no dictation, no paste |
| Clip < 0.35 s or silence only | nothing pasted |
| Image on clipboard before dictation | same image on clipboard after |

## 8. Rules for Claude Code

- Work **phase by phase**; after each phase: run tests + `bench.py`, update `BENCHMARKS.md`, summarize what changed, then stop for manual testing.
- Never add a paid API, telemetry, or network calls other than one-time model downloads from Hugging Face.
- Keep `cleanup.py` pure and fully tested.
- Prefer small, reviewable diffs. No big rewrites unless a phase calls for it.
- If a choice is ambiguous (e.g., py2app vs Swift), present the trade-off and wait.
