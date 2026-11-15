"""Murmur latency benchmark. Runs the same VAD + ASR + cleanup the app uses on bundled clips.

    .venv/bin/python bench.py                                   # model from config.json
    .venv/bin/python bench.py --model mlx-community/whisper-large-v3-turbo --runs 10
    .venv/bin/python bench.py --polish                          # include the local-AI polish stage

Two modes per clip:
  batch   whole clip transcribed after release (v0.1 behaviour, plus VAD trimming)
  stream  the app's live mode: chunks are transcribed during speech. Simulated on an audio
          clock: the worker ticks every 0.3 s of audio and is skipped while still busy, so
          "after release" = time the worker is still busy past the end + the tail transcription.

Paste isn't run here (it would type into the focused app). `after_release` adds the app's
pre-⌘V delay; live numbers are `e2e_ms` / `stages_ms` in history.jsonl.
"""
import argparse
import json
import re
import statistics
import time
import wave
from pathlib import Path

import numpy as np

import asr as asr_backends
from app import CONFIG_PATH, DICT_PATH, SAMPLE_RATE, asr_model_name, load_json
from cleanup import clean_text
from stream import LiveTranscriber
from vad import VAD

CLIPS = Path(__file__).resolve().parent / "bench" / "clips"
CLIP_NAMES = ["short_3s", "medium_10s", "long_30s"]
PASTE_DELAY_MS = 50  # sleep before ⌘V in Murmur.insert


def load_wav(path):
    with wave.open(str(path)) as w:
        assert w.getframerate() == SAMPLE_RATE and w.getnchannels() == 1 and w.getsampwidth() == 2
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return pcm.astype(np.float32) / 32768.0


def wer(ref, hyp):
    norm = lambda s: re.sub(r"[^a-z0-9' ]", " ", s.lower().replace("-", " ")).split()
    r, h = norm(ref), norm(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
    return d[len(h)] / max(len(r), 1)


def pct(values, p):
    """Nearest-rank percentile; with 10 runs, P95 is the max."""
    s = sorted(values)
    return s[min(len(s) - 1, max(0, round(p / 100 * len(s) + 0.5) - 1))]


def run_batch(audio, asr, vad, words, replace, polish_fn):
    t0 = time.perf_counter()
    raw = LiveTranscriber(asr, vad, None, words).finish(audio)
    t1 = time.perf_counter()
    text = clean_text(raw, replace)
    t2 = time.perf_counter()
    if polish_fn and text:
        text = polish_fn(text)
    t3 = time.perf_counter()
    st = {"asr": (t1 - t0) * 1e3, "cleanup": (t2 - t1) * 1e3, "polish": (t3 - t2) * 1e3}
    st["after_release"] = sum(st.values()) + PASTE_DELAY_MS
    return st, text


def run_stream(audio, asr, vad, words, replace, polish_fn):
    lt = LiveTranscriber(asr, vad, None, words)
    dur = len(audio) / SAMPLE_RATE
    pos, busy_until, chunks = lt.tick_s, 0.0, 0
    while pos < dur:
        if busy_until <= pos:
            t = time.perf_counter()
            chunks += lt.step(audio[: int(pos * SAMPLE_RATE)])
            busy_until = pos + (time.perf_counter() - t)
        pos += lt.tick_s
    wait_ms = max(0.0, busy_until - dur) * 1e3
    t0 = time.perf_counter()
    raw = lt.finish(audio)
    t1 = time.perf_counter()
    text = clean_text(raw, replace)
    t2 = time.perf_counter()
    if polish_fn and text:
        text = polish_fn(text)
    t3 = time.perf_counter()
    st = {"asr": wait_ms + (t1 - t0) * 1e3, "cleanup": (t2 - t1) * 1e3, "polish": (t3 - t2) * 1e3}
    st["after_release"] = sum(st.values()) + PASTE_DELAY_MS
    return st, text, chunks


def summarize(runs, key):
    v = [r[key] for r in runs]
    return {"p50": statistics.median(v), "p95": pct(v, 95), "min": min(v), "max": max(v)}


def main():
    config = load_json(CONFIG_PATH, {})
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--model", default=asr_model_name(config))
    ap.add_argument("--polish", action="store_true")
    ap.add_argument("--modes", default="batch,stream")
    ap.add_argument("--json", help="also write results to this file")
    args = ap.parse_args()

    dictionary = load_json(DICT_PATH, {})
    words, replace = dictionary.get("words", []), dictionary.get("replace", {})
    refs = json.loads((CLIPS / "references.json").read_text())
    modes = args.modes.split(",")

    t = time.perf_counter()
    vad = VAD()
    asr = asr_backends.load(args.model, config.get("language", "en"))
    asr.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32) + 1e-4, words)
    load_ms = (time.perf_counter() - t) * 1e3

    polish_fn, polish_log = None, []
    if args.polish:
        from polish import DEFAULT_MODEL, Polisher
        p = Polisher(config.get("polish_model", DEFAULT_MODEL),
                     budget_s=config.get("polish_budget_ms", 400) / 1000)
        p.warm()
        def polish_fn(text):
            out = p.polish(text, "Mail")  # "professional" tone: the longest rewrite
            polish_log.append(p.last_status)
            return out

    print(f"model: {args.model}   runs/clip: {args.runs}   polish: {args.polish}")
    print(f"load + warm-up: {load_ms:.0f} ms\n")
    print(f"{'clip':<11} {'len':>5}  {'mode':<7} {'ASR P50':>8} {'ASR P95':>8} {'after-release P50':>18} {'P95':>7}  WER")
    results = {"model": args.model, "load_ms": load_ms, "clips": {}}
    for name in CLIP_NAMES:
        audio = load_wav(CLIPS / f"{name}.wav")
        secs = len(audio) / SAMPLE_RATE
        results["clips"][name] = {"audio_s": round(secs, 2)}
        for mode in modes:
            runs, text, chunks = [], "", 0
            polish_log.clear()
            for _ in range(args.runs):
                if mode == "batch":
                    st, text = run_batch(audio, asr, vad, words, replace, polish_fn)
                else:
                    st, text, chunks = run_stream(audio, asr, vad, words, replace, polish_fn)
                runs.append(st)
            a, e = summarize(runs, "asr"), summarize(runs, "after_release")
            w = wer(refs[name], text)
            extra = f" ({chunks} early chunks)" if mode == "stream" else ""
            if polish_log:
                extra += "  polish: " + ", ".join(f"{k}×{polish_log.count(k)}" for k in sorted(set(polish_log)))
            print(f"{name:<11} {secs:>4.1f}s  {mode:<7} {a['p50']:>8.0f} {a['p95']:>8.0f} {e['p50']:>18.0f} {e['p95']:>7.0f}  {w:.1%}{extra}")
            results["clips"][name][mode] = {"asr_ms": a, "after_release_ms": e,
                                            "polish_ms": summarize(runs, "polish"),
                                            "wer": w, "text": text, "early_chunks": chunks}
        print(f"{'':19} → {text[:90]!r}")

    print("\nSilence probe (must paste nothing):")
    rng = np.random.default_rng(0)
    probes = {"silence 1.0s": np.zeros(SAMPLE_RATE, dtype=np.float32),
              "silence 3.0s": np.zeros(3 * SAMPLE_RATE, dtype=np.float32),
              "room noise 2.0s": (rng.standard_normal(2 * SAMPLE_RATE) * 0.003).astype(np.float32),
              "loud noise 2.0s": (rng.standard_normal(2 * SAMPLE_RATE) * 0.05).astype(np.float32)}
    results["silence_probe"] = {}
    for label, audio in probes.items():
        cleaned = clean_text(LiveTranscriber(asr, vad, None, words).finish(audio), replace)
        results["silence_probe"][label] = cleaned
        print(f"  {label:<16} would paste={cleaned!r}")

    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
