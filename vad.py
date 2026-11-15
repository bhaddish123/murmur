"""Voice activity detection (Silero VAD, bundled with the pip package, runs on CPU).

`speech_segments` returns [(start, end), ...] in samples. The helpers below it are pure
so they can be tested without the model.
"""
import threading

import numpy as np

SAMPLE_RATE = 16000


class VAD:
    def __init__(self, threshold=0.5):
        import torch
        from silero_vad import load_silero_vad
        torch.set_num_threads(1)  # ~4 ms per second of audio; leave the cores for everything else
        self.torch = torch
        self.model = load_silero_vad()
        self.threshold = threshold
        self.lock = threading.Lock()

    def speech_segments(self, audio):
        from silero_vad import get_speech_timestamps
        if len(audio) < 512:
            return []
        with self.lock:
            ts = get_speech_timestamps(self.torch.from_numpy(np.ascontiguousarray(audio, dtype=np.float32)),
                                       self.model, sampling_rate=SAMPLE_RATE, threshold=self.threshold,
                                       min_speech_duration_ms=120, min_silence_duration_ms=150,
                                       speech_pad_ms=60)
        return [(t["start"], t["end"]) for t in ts]


def speech_seconds(segments, sr=SAMPLE_RATE):
    return sum(e - s for s, e in segments) / sr


def trim_to_speech(audio, segments, pad_s=0.15, sr=SAMPLE_RATE):
    """Cut leading/trailing silence, keeping a little padding. Empty array if there is no speech."""
    if not segments:
        return audio[:0]
    pad = int(pad_s * sr)
    return audio[max(0, segments[0][0] - pad): min(len(audio), segments[-1][1] + pad)]


def find_cut(segments, total, *, min_chunk_s=3.0, min_pause_s=0.6, tail_guard_s=0.3,
             long_pending_s=6.0, long_pause_s=0.25, sr=SAMPLE_RATE):
    """Where to cut a still-growing recording so the part before can be transcribed early.

    Only cuts in the middle of a pause of at least `min_pause_s` (so no word is split, and normal
    mid-sentence hesitations, ~0.2-0.4 s, don't become sentence breaks), at least `min_chunk_s` in, and
    never inside the last `tail_guard_s` (the VAD hasn't settled there yet). Returns a sample
    index, or None if there is no safe place yet.
    """
    if total >= long_pending_s * sr:
        # safety valve: 6 s+ waiting with no long pause; accept a 0.25 s one so the tail stays small
        min_pause_s = min(min_pause_s, long_pause_s)
    gaps = [(a_end, b_start) for (_, a_end), (b_start, _) in zip(segments, segments[1:])]
    if segments:
        gaps.append((segments[-1][1], total))  # trailing silence after the last word
    best = None
    for start, end in gaps:
        end = min(end, total - int(tail_guard_s * sr))
        mid = (start + end) // 2
        if end - start >= min_pause_s * sr and mid >= min_chunk_s * sr:
            best = mid
    return best
