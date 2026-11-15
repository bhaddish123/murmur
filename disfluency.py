"""Optional restart/filler removal with the Clausa disfluency detector (Settings → Remove restarts and fillers).

Clausa (oldriku/Clausa, XLM-RoBERTa base, CC BY-NC-SA 4.0: personal use only) labels each word
fluent or disfluent: fillers, repeats, false starts, self-corrections. It can only delete words, never
write new ones. Runs on the Mac's GPU (~26 ms a dictation on an M2). One-time download ~1.1 GB.
The guards (short dictations, max share removed, capitals) are cleanup.remove_disfluent.
"""
import threading

from cleanup import disfluency_words, remove_disfluent

MODEL = "oldriku/Clausa"


class Disfluency:
    def __init__(self, model=MODEL):
        import torch
        from transformers import AutoModelForTokenClassification, AutoTokenizer
        self.torch = torch
        self.device = "mps" if torch.backends.mps.is_available() else "cpu"
        self.tok = AutoTokenizer.from_pretrained(model)
        self.model = AutoModelForTokenClassification.from_pretrained(model).eval().to(self.device)
        self.lock = threading.Lock()
        self.labels(["warm", "up", "the", "gpu", "kernels", "once"])

    def labels(self, words):
        """Model card recipe: a word's label is the majority over its subword tokens (a tie = fluent)."""
        enc = self.tok(words, is_split_into_words=True, return_tensors="pt", truncation=True, max_length=512)
        with self.lock, self.torch.no_grad():
            pred = self.model(**{k: v.to(self.device) for k, v in enc.items()}).logits.argmax(-1)[0].tolist()
        votes = {}
        for i, w in enumerate(enc.word_ids()):
            if w is not None:
                votes.setdefault(w, []).append(pred[i])
        return [int(sum(v) > len(v) / 2) for v in (votes.get(i, [0]) for i in range(len(words)))]

    def clean(self, raw, keep_words=()):
        """(text with restarts and fillers removed, removed words). Unchanged if a guard says so."""
        words, _ = disfluency_words(raw)
        if not words:
            return raw, []
        return remove_disfluent(raw, self.labels(words), keep_words)
