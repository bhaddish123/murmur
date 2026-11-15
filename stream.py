"""Transcribe while the user is still talking, so only the last bit is left after key release.

While recording, a worker looks at the audio every `tick_s`. When the VAD finds a pause at
least `min_chunk_s` into the uncommitted audio, everything up to the middle of that pause is
transcribed right away. On release, `finish()` waits for any chunk in flight and transcribes
only the tail.

Every chunk is trimmed to speech by the VAD and dropped if it's silence or a known Whisper
hallucination. `asr`, `vad` and `get_audio` are injected so tests can fake them.
"""
import threading

from cleanup import is_hallucination, join_chunks
from vad import find_cut, speech_seconds, trim_to_speech


class LiveTranscriber:
    def __init__(self, asr, vad, get_audio, words=None, *, tick_s=0.3, min_chunk_s=3.0):
        self.asr, self.vad, self.get_audio, self.words = asr, vad, get_audio, words
        self.tick_s, self.min_chunk_s = tick_s, min_chunk_s
        self.pieces, self.committed, self.speech_s = [], 0, 0.0
        self._stop = threading.Event()
        self._worker = None

    # ---- shared step -------------------------------------------------------
    def _transcribe_chunk(self, chunk):
        segments = self.vad.speech_segments(chunk)
        speech = speech_seconds(segments)
        self.speech_s += speech
        if not segments:
            return
        text = self.asr.transcribe(trim_to_speech(chunk, segments), self.words).strip()
        if text and not is_hallucination(text, speech):
            self.pieces.append(text)

    def step(self, audio):
        """Commit one chunk if there's a safe cut. Returns True if it did."""
        pending = audio[self.committed:]
        cut = find_cut(self.vad.speech_segments(pending), len(pending), min_chunk_s=self.min_chunk_s)
        if cut is None:
            return False
        self._transcribe_chunk(pending[:cut])
        self.committed += cut
        return True

    # ---- live use ----------------------------------------------------------
    def start(self):
        def loop():
            while not self._stop.wait(self.tick_s):
                try:
                    self.step(self.get_audio())
                except Exception as e:  # never break the recording because of a chunk
                    print("Streaming chunk failed:", e)
        self._worker = threading.Thread(target=loop, daemon=True, name="murmur-stream")
        self._worker.start()

    def finish(self, audio):
        """Stop the worker, transcribe whatever is left, return the raw joined text."""
        self._stop.set()
        if self._worker:
            self._worker.join()
        tail = audio[self.committed:]
        if len(tail):
            self._transcribe_chunk(tail)
        return join_chunks(self.pieces, self.words or ())

    def cancel(self):
        self._stop.set()
