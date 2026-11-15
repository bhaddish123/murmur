"""Optional local-AI polish, in-process with mlx-lm (no server, no network after the one-time download).

Hard time budget: tokens are streamed and generation stops the moment the budget is spent,
in which case the caller keeps the rule-based text. Prompt and output checks are the pure
functions `polish_messages` / `accept_polish` in cleanup.py.
"""
import threading
import time

from cleanup import accept_polish, polish_messages

DEFAULT_MODEL = "mlx-community/Llama-3.2-1B-Instruct-4bit"


class Polisher:
    def __init__(self, model=DEFAULT_MODEL, budget_s=0.4):
        self.model_name, self.budget_s = model, budget_s
        self.model = self.tokenizer = None
        self.lock = threading.Lock()
        self.last_status = "not run"

    def warm(self):
        from mlx_lm import load
        self.model, self.tokenizer = load(self.model_name)
        self._generate("Hello there.", "Mail", budget_s=30)  # compile kernels once

    def _generate(self, text, app_name, budget_s):
        from mlx_lm import stream_generate
        messages = polish_messages(text, app_name)
        if messages is None:
            return None, "skipped (exact app)"
        prompt = self.tokenizer.apply_chat_template(messages, add_generation_prompt=True, tokenize=False)
        # the fix is about as long as the input; ~1.3 tokens per word, plus slack
        max_tokens = int(len(text.split()) * 1.6) + 16
        deadline = time.perf_counter() + budget_s
        out, finished = [], False
        with self.lock:
            for resp in stream_generate(self.model, self.tokenizer, prompt, max_tokens=max_tokens):
                out.append(resp.text)
                if resp.finish_reason is not None:
                    finished = resp.finish_reason == "stop"
                    break
                if time.perf_counter() > deadline:
                    return None, "timeout"
        if not finished:
            return None, "too long"
        return "".join(out), "ok"

    def polish(self, text, app_name):
        """Polished text, or the input unchanged if skipped, over budget, or implausible."""
        if self.model is None:
            self.last_status = "not loaded"
            return text
        try:
            out, status = self._generate(text, app_name, self.budget_s)
        except Exception as e:
            out, status = None, f"error: {e}"
        accepted = accept_polish(text, out) if out else None
        if out and accepted is None:
            status = "rejected"
        self.last_status = status
        return accepted or text
