"""Remove restarts and fillers (Clausa). Pure guard logic, app wiring, and the real model on real dictations."""
from unittest import mock

import pytest

from cleanup import disfluency_words, remove_disfluent


def labels_for(raw, drop_words):
    """Fake model output: mark the listed word positions (by index in the model's word list) as disfluent."""
    words, _ = disfluency_words(raw)
    return [1 if i in drop_words else 0 for i in range(len(words))]


def test_self_correction_removed():
    raw = "Number one, I measured the audited the code against eleven known weaknesses."
    text, removed = remove_disfluent(raw, labels_for(raw, {3, 4}))
    assert text == "Number one, I audited the code against eleven known weaknesses."
    assert removed == ["measured", "the"]


@pytest.mark.parametrize("raw", ["Safe note.", "One thing though, I'm realizing", "Testing, testing"])
def test_short_dictations_are_never_touched(raw):
    """Real cases Clausa damaged in the experiment: 'Safe note' vanished, 'I'm realizing' was cut."""
    words, _ = disfluency_words(raw)
    assert remove_disfluent(raw, [1] * len(words)) == (raw, [])


def test_refuses_to_remove_more_than_a_third():
    raw = "one two three four five six seven eight nine"
    assert remove_disfluent(raw, [1, 1, 1, 1, 0, 0, 0, 0, 0]) == (raw, [])


def test_kept_repeat_takes_the_removed_attempts_case():
    raw = "how it is structured, it's not It's not as accurate as before."
    words, _ = disfluency_words(raw)
    i = words.index("it's")
    text, _ = remove_disfluent(raw, [1 if k in (i, i + 1) else 0 for k in range(len(words))])
    assert text == "how it is structured, it's not as accurate as before."


def test_names_keep_their_capital():
    raw = "I talked to the to Bereket about the plan today"
    text, _ = remove_disfluent(raw, labels_for(raw, {3, 4}), keep_words=["Bereket"])
    assert text == "I talked to Bereket about the plan today"


def test_sentence_end_on_a_removed_word_is_kept():
    raw = "so we should ship it today um. Then we can rest a bit"
    text, _ = remove_disfluent(raw, labels_for(raw, {6}))
    assert text == "so we should ship it today. Then we can rest a bit"


def test_label_count_mismatch_is_ignored():
    raw = "one two three four five six seven"
    assert remove_disfluent(raw, [1, 0]) == (raw, [])


# ---- app wiring -----------------------------------------------------------------------------

app = pytest.importorskip("app")


def test_off_by_default():
    assert app.Murmur.DEFAULTS["remove_disfluencies"] is False


def test_pipeline_runs_detector_before_cleanup_and_logs_removed(monkeypatch):
    import numpy as np
    m = app.Murmur.__new__(app.Murmur)
    m.config = {"remove_disfluencies": True}
    m.state, m.polisher, m.context_thread, m.context, m.focus, m.last_text = "busy", None, None, (None, None), None, ""
    live = mock.Mock(finish=lambda audio: "so I measured the audited the code today um for real now")
    m.disfluency = mock.Mock(clean=lambda raw, keep: ("so I audited the code today for real now", ["measured", "the", "um"]))
    pasted, logged = [], {}
    m.insert = lambda text, *a: (pasted.append(text), (0.0, 0.0, "paste"))[1]
    m.log = lambda *a, **k: logged.update(k.get("extra") or {})
    monkeypatch.setattr(app, "load_json", lambda p, d: {"words": [], "replace": {}})
    m.process(np.zeros(16000, np.float32), "Notes", None, live)
    assert pasted == ["So I audited the code today for real now"]
    assert logged["disfluent_removed"] == ["measured", "the", "um"]


def test_detector_failure_never_blocks_the_paste(monkeypatch):
    import numpy as np
    m = app.Murmur.__new__(app.Murmur)
    m.config = {"remove_disfluencies": True}
    m.state, m.polisher, m.context_thread, m.context, m.focus, m.last_text = "busy", None, None, (None, None), None, ""
    m.disfluency = mock.Mock(clean=mock.Mock(side_effect=RuntimeError("GPU busy")))
    pasted = []
    m.insert = lambda text, *a: (pasted.append(text), (0.0, 0.0, "paste"))[1]
    m.log = lambda *a, **k: None
    monkeypatch.setattr(app, "load_json", lambda p, d: {"words": [], "replace": {}})
    m.process(np.zeros(16000, np.float32), "Notes", None, mock.Mock(finish=lambda a: "ship it today please now"))
    assert pasted == ["Ship it today please now"]


# ---- the real model on real dictations ---------------------------------------------------------

@pytest.fixture(scope="module")
def clausa():
    pytest.importorskip("transformers")
    from huggingface_hub import try_to_load_from_cache
    if not isinstance(try_to_load_from_cache("oldriku/Clausa", "config.json"), str):
        pytest.skip("Clausa not downloaded")
    from disfluency import Disfluency
    return Disfluency()


@pytest.mark.model
@pytest.mark.parametrize("raw, gone", [
    ("Number one, I measured the audited the code against eleven known weaknesses.", "measured the"),
    ("Is there any like training data I could take or sources from online", "any like"),
])
def test_real_model_removes_real_disfluencies(clausa, raw, gone):
    text, removed = clausa.clean(raw)
    assert removed and gone not in text


@pytest.mark.model
@pytest.mark.parametrize("raw", ["Safe note.", "One thing though, I'm realizing"])
def test_real_model_leaves_short_dictations_alone(clausa, raw):
    assert clausa.clean(raw) == (raw, [])
