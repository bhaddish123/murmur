"""Speech-to-text backends, chosen by model name (config.json `whisper_model`).

- any name containing "parakeet" → parakeet-mlx (English only, fast, no 30 s padding)
- anything else → mlx-whisper

Both take 16 kHz mono float32 audio and the dictionary `words` list:
Whisper gets them as `initial_prompt`; Parakeet gets them as a beam-search word boost.
A lock serialises calls, because the streaming worker and the final tail share one model.
"""
import threading

import numpy as np

SAMPLE_RATE = 16000


class Whisper:
    def __init__(self, model, language="en"):
        self.model, self.language = model, language
        self.lock = threading.Lock()

    def transcribe(self, audio, words=None):
        import mlx_whisper
        prompt = ", ".join(words) if words else None
        with self.lock:
            out = mlx_whisper.transcribe(audio, path_or_hf_repo=self.model, language=self.language,
                                         initial_prompt=prompt, condition_on_previous_text=False)
        return out.get("text", "")


class Parakeet:
    BOOST_WEIGHT = 2.0  # log-prob bonus per dictionary word; higher = more eager to spell it your way

    def __init__(self, model, language="en"):
        from parakeet_mlx import from_pretrained
        self.model = model
        self.m = from_pretrained(model)
        self.lock = threading.Lock()
        self._boost_key, self._decoding = None, None

    def _decoding_for(self, words):
        from parakeet_mlx import boost
        from parakeet_mlx.parakeet import Beam, DecodingConfig, Greedy
        key = tuple(words or ())
        if key != self._boost_key:
            if key:
                # boosting needs beam search; greedy decoding ignores the booster
                weights = {w: self.BOOST_WEIGHT for w in key}
                machine = boost.lift(boost.words(weights), self.m.vocabulary)
                self._decoding = DecodingConfig(decoding=Beam(beam_size=4, booster=machine))
            else:
                self._decoding = DecodingConfig(decoding=Greedy())
            self._boost_key = key
        return self._decoding

    def transcribe(self, audio, words=None):
        import mlx.core as mx
        from parakeet_mlx.audio import get_logmel
        cfg = self.m.preprocessor_config
        if len(audio) < cfg.hop_length * 4:
            return ""
        # trailing silence: with too little, boosted beam search cuts the last word ("please" -> "ple",
        # "workflow" -> "workfl"). 0.3 s wasn't enough once the dictionary grew; 0.6 s fixed every case.
        audio = np.concatenate([audio.astype(np.float32), np.zeros(int(0.8 * SAMPLE_RATE), np.float32)])
        with self.lock:
            # float32 in: get_logmel views the complex STFT in the input dtype, which breaks for bfloat16
            mel = get_logmel(mx.array(audio.astype(np.float32)), cfg)
            return self.m.generate(mel, decoding_config=self._decoding_for(words))[0].text


def load(model, language="en"):
    if "parakeet" in model.lower():
        return Parakeet(model, language)
    return Whisper(model, language)
