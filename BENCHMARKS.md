# Murmur benchmarks

Target (guide §3): **≤ 700 ms from key release to text appearing, P95, for a 10-second utterance.**

How to reproduce:

```bash
.venv/bin/python bench.py --runs 10 --json bench/baseline_v0.1.json
```

- Clips live in `bench/clips/`, generated locally by macOS `say` (`bench/make_clips.sh`, texts in `references.json`).
  They are clean synthetic speech, so WER here is a best case; real mic audio will be worse.
- `est_after_release` = audio + asr + cleanup + polish + the app's fixed 50 ms pre-⌘V delay.
  The real number from live use is `e2e_ms` in `history.jsonl` (key release → ⌘V sent), with `stages_ms` breaking it down.
- 10 runs per clip after one warm-up call. P95 uses nearest rank, so with 10 runs it equals the max.

---

## Baseline: v0.1 (2026-11-14)

Machine: MacBook Air, Apple M2, 16 GB, macOS 26.5.1 · Model: `mlx-community/whisper-large-v3-turbo` · Polish: off

Model warm-up (load + first call): **4,232 ms**

| Clip | Length | audio | ASR P50 | ASR P95 | cleanup | **est. after release P50** | **P95** | WER |
|---|---|---|---|---|---|---|---|---|
| short_3s | 2.8 s | 0.3 ms | 1,263 ms | 1,289 ms | 0.1 ms | **1,314 ms** | **1,340 ms** | 0.0 % |
| medium_10s | 9.3 s | 0.5 ms | 1,481 ms | 1,531 ms | 0.2 ms | **1,531 ms** | **1,581 ms** | 0.0 % |
| long_30s | 30.9 s | 1.4 ms | 3,220 ms | 3,756 ms | 0.3 ms | **3,283 ms** | **3,807 ms** | 0.0 % |

**vs target:** 10 s clip P95 is **1,581 ms, about 2.3× over the 700 ms budget.**

What the numbers say:

- **ASR is ~97 % of the time.** Cleanup is under 1 ms. Audio handoff is under 2 ms. Paste adds a fixed 50 ms.
- **A floor of ~1.25 s even for a 3 s clip.** That cost doesn't scale with length, so per-call overhead
  (encoding one padded 30 s window plus decoding) dominates. Streaming alone won't fix the tail; Phase 2's model
  comparison (distil-Whisper, Parakeet) matters as much.
- **The 30 s clip crosses one Whisper window** (30.9 s → two windows), which is why it more than doubles.
- **The clipboard restore isn't in the felt latency**, but it holds the app busy for another fixed 350 ms after
  every paste. A new dictation started in that window is silently ignored.
- Live history agrees: the two v0.1 entries in `history.jsonl` show 1.88 s (2.0 s audio) and 1.92 s (9.6 s audio)
  for the old `latency_s` metric (pipeline start → clipboard restored, ≈ ASR + 400 ms).

### Silence probe (weakness #3)

| Input | Whisper output | Would be pasted |
|---|---|---|
| 1.0 s digital silence | `" Thank you."` | `Thank you.` |
| 3.0 s digital silence | `" Thank you"` | `Thank you` |
| 2.0 s low room noise | `" Thank you."` | `Thank you.` |

All three hallucinate, and nothing in the app stops them. The only guard is the 0.35 s minimum length.

### Regression suite (`tests/test_cleanup.py`)

18 passed, 2 xfailed (both strict, both are known weaknesses):

- §7 row 8 (silence pastes nothing): **fails today**, pastes "Thank you". Weakness #3.
- §7 row 9 (clipboard image survives): **fails today**, image destroyed. Weakness #4.

All other §7 rows pass.

---

## Phase 2: Speed (2026-11-14)

Same machine. Pipeline is now: warm mic + 0.3 s pre-roll → Silero VAD → streaming chunks cut in pauses → tail only after release.
`stream` simulates live use (chunks transcribed during speech, on an audio clock); `batch` = whole clip after release.

> **Noise warning:** during these runs the Mac had ~8–10 GB in swap, plus a live-wallpaper app and
> video decoding competing for the GPU. The same Whisper turbo call took 1.3 s in Phase 1 and 2.6–3.5 s
> here. Treat absolute numbers as pessimistic. The model ranking held in every run.

### Model comparison: after-release latency, P50 / P95 (ms), dictionary words on

| Model | 2.8 s clip, stream | **9.3 s clip, stream** | 30.9 s clip, stream | 9.3 s batch | Notes |
|---|---|---|---|---|---|
| **parakeet-tdt-0.6b-v2** (chosen) | 370 / 393 | **419 / 450** | 459 / 642 | 816 / 835 | first, cooler run |
| parakeet-tdt-0.6b-v2 (re-run, hot) | 485 / 1378 | 560 / 923 | 397 / 471 | 1222 / 2477 | ran last, under load |
| whisper-large-v3-turbo | 2811 / 3032 | 3050 / 3180 | 2888 / 3320 | 3369 / 3539 | Phase 1 baseline was 1531 / 1581 (batch) |
| distil-whisper-large-v3 | 2338 / 2494 | 2414 / 2890 | 2576 / 3691 | 2570 / 2767 | |

All WERs on the synthetic clips were 0–3 %. A harder names test (one sentence, all dictionary words) decided it:

| Model | Output | ms |
|---|---|---|
| parakeet + word boost | Bereket Haddish talked to Rammy about Trainerize, Plaid, and the AppSec review in West Chester with Everett | 630 |
| parakeet, no boost | Barekit Hedish … Ramy … TrainerEyes … AppS Sec … Westchester | 315 |
| whisper turbo + prompt | Bereket**,** Haddish … Rammy … Trainerize … AppSec … West Chester | 1554 |
| distil-whisper + prompt | Berekett Hedhattis … Rami … trainerize … app's SEC … Westchester | 1459 |

**Pick: Parakeet with dictionary word boosting.** It's 4–7× faster than both Whisper variants and the only
one that got every name right. It's English only, so switch the model in Settings for other languages.
Distil-Whisper keeps the full large encoder, so it's no faster than turbo and less accurate.

Why streaming matters most for long clips: Whisper pads every call to a 30 s window (~1.3 s floor even
for 1 s of audio), so with Whisper, streaming can't get below that floor. Parakeet has no padding, so the
tail after release stays ~0.35–0.5 s regardless of how long you talked (30.9 s clip: 3,234 ms batch → 397 ms streamed).

### Exit criteria

- **P95 ≤ 700 ms on the 10 s clip:** **met on the cool run (450 ms), missed under load (923 ms).**
  Re-run `bench.py` with the wallpaper app quit to confirm. P50 was under 700 ms in every run.
- **No clipped first words in 20 manual tries:** *needs you.* The unit test proves the 0.3 s pre-roll is prepended.
- **Silence:** fixed. 1 s / 3 s silence and quiet / loud noise all paste nothing (they pasted "Thank you." in Phase 1).

---

## Phase 3: Quality (2026-11-14)

### Local AI polish (`mlx-lm`, Llama-3.2-1B-Instruct-4bit, 400 ms budget)

| Clip | after release P50 / P95 with polish on | Outcome |
|---|---|---|
| 2.8 s | 828 / 893 ms | timeout ×5 |
| 9.3 s | 923 / 1009 ms | timeout ×5 |
| 30.9 s | 864 / 904 ms | timeout ×5 |

Unbudgeted, the model needs 0.5–1.1 s, and its output isn't usable. Asked to fix
"Send the weekly report to Andrew before lunch please", it wrote an email ("Subject: Weekly Report… Dear Andrew…
Best regards, [Your Name]"). The safety check (`accept_polish`) rejects output like that, so nothing invented is ever
pasted. But **polish adds ~0.45 s and never changes anything on this Mac, so it stays off by default.**
A 3B model might follow instructions but would be ~3× slower still. Wispr's 250 ms needs server GPUs.

### Exit criteria

- **20 real dictations across Slack, Gmail (Chrome), VS Code, Notes, Messages with ≤ 1 fix:** *needs you.*
  Each history entry now records `insert` (paste / paste-unconfirmed / ax) and `context` (whether cursor text was readable).
- Section 7 row 9 (image on clipboard survives): **fixed**. The real-clipboard test passes.

## Test suite

122 passed (Phase 1: 18 passed + 2 strict xfails; both are fixed now).

### Polish re-test: Llama-3.2-3B-Instruct-4bit (2026-11-14)

Five sentences, three of them real dictations from `history.jsonl`. Warm timings, no budget, Mac at ~8 GB swap.

| App (tone) | ms | Result |
|---|---|---|
| Mail | 917 | Good: "Send the weekly report to Andrew before lunch, please." |
| Mail | 1819 | Good: split a run-on into two punctuated sentences |
| Mail | 1838 | **Not fixed:** "was used was made" self-correction only gained commas |
| Google Chrome | 2363 | **Wrong:** "I measured the audited" became "I measured and audited"; "v0.1" became "version 0.1" |
| Messages | 1082 | Good: "Hey, are you free tonight? I was thinking we could get dinner." |

Unlike the 1B model, it never invented content (5/5 accepted by the guard). But it's 0.9–2.4 s, so with the
400 ms budget it would time out every time, and it doesn't repair self-corrections. **Still off by default.**
Load + warm-up: 10.8 s, ~1.7 GB on disk, and ~2 GB more RAM, which a Mac already swapping can't spare.

### Chunk cutting retuned after real use (2026-11-14)

Real dictation showed the 0.25 s pause threshold cutting at normal hesitations, so the model ended
half-sentences with "." or "?" ("…test this? properly."). Chunks now cut only at pauses ≥ 0.6 s, or ≥ 0.25 s
once 6 s of audio is waiting. A chunk the model starts in lowercase is merged back into the previous
sentence. Streaming after the change (Parakeet, 5 runs): 10 s clip 484 / 662 ms P50 / P95, 30 s clip 488 / 499 ms.
With 0.6 s only (no 6 s valve) these synthetic clips never streamed: 10 s clip 981 / 1038 ms, 30 s clip ~3.3 s.

### Last-word cut fixed, py2app build (2026-11-14)

- Boosted beam search cut the final word when audio ended right at speech ("workflow" → "workfl"), once the
  dictionary reached 5+ words. Trailing padding raised from 0.3 s to 0.8 s: WER is now 0.0 % on all three clips
  (the 10 s clip was 3.0 %). Streaming after the fix (5 runs): 10 s clip 551 / 718 ms P50 / P95,
  30 s clip 491 / 619 ms. One 2.8 s run spiked to 3.1 s under memory pressure (P95 = max at 5 runs).
- py2app: builds a 1.0 GB self-contained app in ~3 min, after three fixes (deep-recursion limit for PyTorch's
  import graph; a placeholder zlib file, since uv's Python has zlib built in; copying the `mlx` and
  `tiktoken_ext` namespace packages in by hand). Its `--selftest` transcribes the 10 s clip word for word the
  same as the source build. Cold start 16 s (source: 7 s). Menu bar, hotkey and permissions are untested.

### Restart / filler removal: Clausa disfluency detector (2026-11-14)

Tested on all 60 unique real dictations in `history.jsonl` (`oldriku/Clausa`, XLM-RoBERTa base, run before
the rule cleanup). Median 26 ms per dictation on the M2's GPU (178 ms on CPU). It changed 29 of 60:

- **~18 clearly better:** "I measured the audited the code" → "I audited the code"; "Build me some make some
  documents" → "Make some documents"; "the CS CSV" → "the CSV"; most filler "like" / "you know".
- **~6 neutral:** drops opening "So", "Well", "Oh", "now".
- **~5 worse:** deleted "Safe note" entirely, cut "One thing though, I'm realizing" to "One thing though,",
  removed the wrong "was" in "was used was made", and collapsed "Testing, testing".

Shipped as an opt-in setting (off by default) with guards that block the worst cases: no change under 6 words,
no change if more than a third would go, and a kept repeat takes the removed attempt's lowercase. The wrong-"was"
type of error can still happen.
