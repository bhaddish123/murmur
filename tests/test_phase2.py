"""Phase 2: VAD helpers, hallucination filter, streaming chunker, pre-roll recorder."""
import numpy as np
import pytest

from cleanup import is_hallucination
from stream import LiveTranscriber
from vad import find_cut, speech_seconds, trim_to_speech

SR = 16000
s = lambda sec: int(sec * SR)


# ---- hallucination filter (pure) ----------------------------------------------

@pytest.mark.parametrize("text", ["Thanks for watching!", " Subtitles by the Amara.org community", "", "  ...  "])
def test_always_dropped(text):
    assert is_hallucination(text, speech_s=5.0)


@pytest.mark.parametrize("text", ["Thank you.", "you", "Bye."])
def test_short_stock_phrase_dropped_when_almost_no_speech(text):
    assert is_hallucination(text, speech_s=0.2)


@pytest.mark.parametrize("text", ["Thank you.", "Bye."])
def test_real_thank_you_kept(text):
    """Someone actually dictating 'Thank you.' must still get it."""
    assert not is_hallucination(text, speech_s=0.7)


def test_normal_text_kept():
    assert not is_hallucination("Thank you for the update, see you Monday.", speech_s=0.1)


# ---- VAD helpers (pure) ---------------------------------------------------------

def test_trim_to_speech_pads_and_clips():
    audio = np.arange(s(3), dtype=np.float32)
    out = trim_to_speech(audio, [(s(1), s(2))], pad_s=0.1)
    assert out[0] == s(0.9) and out[-1] == s(2.1) - 1


def test_trim_no_speech_is_empty():
    assert len(trim_to_speech(np.ones(s(1), np.float32), [])) == 0


def test_speech_seconds():
    assert speech_seconds([(0, s(0.5)), (s(1), s(1.25))]) == pytest.approx(0.75)


def test_find_cut_waits_for_min_chunk():
    segs = [(0, s(1)), (s(1.5), s(2))]  # pause at 1.0–1.5, but only 1 s in
    assert find_cut(segs, s(2.5), min_chunk_s=3.0) is None


def test_find_cut_cuts_mid_pause():
    segs = [(0, s(3.0)), (s(3.8), s(5))]
    assert find_cut(segs, s(5.5), min_chunk_s=3.0) == s(3.4)


@pytest.mark.parametrize("gap", [0.1, 0.25, 0.4, 0.55])
def test_find_cut_ignores_hesitations(gap):
    """Regression: a 0.25 s threshold cut at normal hesitations ("test this? properly.")."""
    segs = [(0, s(3.0)), (s(3.0 + gap), s(5))]
    assert find_cut(segs, s(5.2), min_chunk_s=3.0) is None


def test_find_cut_never_cuts_in_unsettled_tail():
    segs = [(0, s(3.5))]  # silence after 3.5, but recording is only at 3.7
    assert find_cut(segs, s(3.7), min_chunk_s=3.0) is None


def test_find_cut_uses_trailing_silence():
    segs = [(0, s(3.5))]
    assert find_cut(segs, s(4.6), min_chunk_s=3.0) == (s(3.5) + s(4.3)) // 2


def test_find_cut_picks_latest_gap():
    segs = [(0, s(3)), (s(3.8), s(6)), (s(6.8), s(8))]
    assert find_cut(segs, s(8.2)) == s(6.4)


# ---- streaming transcriber with fakes --------------------------------------------

class FakeVAD:
    """Speech wherever the signal is non-zero."""
    def speech_segments(self, audio):
        on = np.abs(audio) > 0
        segs, start = [], None
        for i in range(0, len(audio), 160):
            v = on[i:i + 160].any()
            if v and start is None:
                start = i
            if not v and start is not None:
                segs.append((start, i)); start = None
        if start is not None:
            segs.append((start, len(audio)))
        return segs


class FakeASR:
    def __init__(self, reply=None):
        self.calls, self.reply = [], reply

    def transcribe(self, audio, words=None):
        self.calls.append(len(audio))
        return self.reply if self.reply is not None else f"Chunk{len(self.calls)}."


def speech(sec):
    return np.full(s(sec), 0.1, np.float32)


def silence(sec):
    return np.zeros(s(sec), np.float32)


def test_streaming_commits_early_and_only_tail_after_release():
    audio = np.concatenate([speech(3.2), silence(0.8), speech(2.0), silence(0.8), speech(1.0)])
    asr = FakeASR()
    lt = LiveTranscriber(asr, FakeVAD(), None)
    for t in np.arange(0.3, len(audio) / SR, 0.3):
        lt.step(audio[: s(t)])
    early = len(asr.calls)
    assert early >= 1 and lt.committed > 0
    assert lt.finish(audio).startswith("Chunk1. Chunk2.")
    assert len(asr.calls) == early + 1  # exactly one more call: the tail


def test_silence_only_never_calls_asr():
    asr = FakeASR()
    assert LiveTranscriber(asr, FakeVAD(), None).finish(silence(3)) == ""
    assert asr.calls == []


def test_hallucinated_chunk_dropped():
    """A tiny blip of 'speech' that Whisper turns into 'Thank you.' is dropped."""
    audio = np.concatenate([silence(1), speech(0.1), silence(1)])
    assert LiveTranscriber(FakeASR("Thank you."), FakeVAD(), None).finish(audio) == ""


def test_no_streaming_is_one_call():
    asr = FakeASR()
    audio = np.concatenate([speech(4), silence(0.5), speech(4)])
    LiveTranscriber(asr, FakeVAD(), None).finish(audio)
    assert len(asr.calls) == 1


# ---- pre-roll recorder -------------------------------------------------------------

app = pytest.importorskip("app")


def feed(rec, seconds, value):
    for _ in range(round(seconds * SR / rec.BLOCK)):
        rec._callback(np.full((rec.BLOCK, 1), value, np.float32), rec.BLOCK, None, None)


def test_preroll_prepends_audio_from_before_key_down(monkeypatch):
    rec = app.Recorder(warm=True, preroll_s=0.3)
    monkeypatch.setattr(rec, "_healthy", lambda: True)
    feed(rec, 2.0, 0.5)   # mic warm, nobody pressing: only the last 0.3 s is kept
    rec.start()
    feed(rec, 1.0, 0.9)
    audio = rec.stop()
    pre = audio[audio == 0.5]
    assert len(pre) == pytest.approx(0.3 * SR, abs=rec.BLOCK)
    assert (audio[: len(pre)] == 0.5).all()  # pre-roll is at the front
    assert len(audio[audio == 0.9]) == pytest.approx(SR, abs=rec.BLOCK)


def test_ring_only_keeps_preroll_while_idle():
    rec = app.Recorder(warm=True, preroll_s=0.3)
    feed(rec, 5.0, 0.5)
    kept = sum(len(b) for b in rec.ring)
    assert kept <= 0.3 * SR + rec.BLOCK and rec.chunks == []


def test_long_stretch_without_long_pause_still_cuts():
    """Safety valve: after 6 s of pending audio, a 0.25-0.35 s pause is enough to cut."""
    segs = [(0, s(6.5)), (s(6.85), s(8))]
    assert find_cut(segs, s(8.2)) == (s(6.5) + s(6.85)) // 2


def test_short_dictation_keeps_strict_pause_rule():
    segs = [(0, s(3.5)), (s(3.85), s(5))]
    assert find_cut(segs, s(5.2)) is None


@pytest.mark.model
@pytest.mark.parametrize("clip, last_word", [("short_3s", "please"), ("medium_10s", "workflow")])
def test_last_word_not_cut_with_full_dictionary(clip, last_word):
    """Regression: boosted beam search cut 'workflow' to 'workfl' when audio ended right at speech."""
    pytest.importorskip("mlx")
    import json
    import wave
    from pathlib import Path
    import asr
    root = Path(__file__).resolve().parent.parent
    with wave.open(str(root / "bench" / "clips" / f"{clip}.wav")) as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    words = json.loads((root / "dictionary.json").read_text())["words"]
    out = asr.load("mlx-community/parakeet-tdt-0.6b-v2").transcribe(audio, words)
    assert out.rstrip(".!? ").lower().endswith(last_word)
