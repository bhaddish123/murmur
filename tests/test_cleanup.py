"""Regression tests for MURMUR_UPGRADE_GUIDE.md §7, one test (or group) per row.

Rows 1–6 test cleanup.py (pure). Rows 7–9 are app.py behaviours, tested here too so the
whole table lives in one place. (Rows 8 and 9 were strict xfails in Phase 1; Phase 2 fixed
row 8 with VAD + a hallucination filter, Phase 3 fixed row 9 with full NSPasteboard restore.)
"""
import base64
import threading
from unittest import mock

import numpy as np
import pytest

from cleanup import clean_text

SNIPPET = "me@example.com"
REPLACE = {"app sec": "AppSec", "get hub": "GitHub", "chat gpt": "ChatGPT", "insert my email": SNIPPET}


# ---- §7 rows 1–6: cleanup.py -------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    # row 1: fillers + stutter repeat + capitalization
    ("um so I was thinking uh we should push the the fix today",
     "So I was thinking we should push the fix today"),
    # row 2: "Actually, scratch that" drops the sentence before it, lead-in included
    ("Send it to Everett. Actually, scratch that, send it to Andrew.", "Send it to Andrew."),
    # row 3: bare "Scratch that."
    ("Meet at five. Scratch that. Meet at six.", "Meet at six."),
    # row 4: spoken line / paragraph breaks
    ("first point new line second point new paragraph third point",
     "First point\nSecond point\n\nThird point"),
    # row 5: dictionary replacements
    ("I work in app sec and push to get hub.", "I work in AppSec and push to GitHub."),
], ids=["fillers", "actually-scratch-that", "scratch-that", "line-breaks", "dictionary"])
def test_section7_cleanup_rows(raw, expected):
    assert clean_text(raw, REPLACE) == expected


@pytest.mark.parametrize("raw, expected", [
    ("Email me. insert my email", f"Email me. {SNIPPET}"),   # row 6 as written
    ("insert my email", SNIPPET),                            # snippet at start of utterance
    ("Email me. Insert my email.", f"Email me. {SNIPPET}."),  # Whisper capitalised the command
])
def test_section7_row6_snippet_not_capitalized(raw, expected):
    assert clean_text(raw, REPLACE) == expected


def test_real_dictionary_has_email_snippet():
    """Row 6 relies on the snippet existing in the user's dictionary.json."""
    import json
    from app import DICT_PATH
    replace = json.loads(DICT_PATH.read_text())["replace"]
    out = clean_text("Email me. insert my email", replace)
    assert out == "Email me. " + replace["insert my email"]


def test_cleanup_is_pure_and_offline():
    """clean_text must not touch the network or filesystem (guide §8)."""
    with mock.patch("urllib.request.urlopen", side_effect=AssertionError("network")), \
         mock.patch("builtins.open", side_effect=AssertionError("filesystem")):
        assert clean_text("um hello there", REPLACE) == "Hello there"


# ---- §7 rows 7–9: app.py -----------------------------------------------------

app = pytest.importorskip("app")  # needs the macOS deps from setup.sh
from pynput import keyboard  # noqa: E402

SR = app.SAMPLE_RATE


class FakeRecorder:
    def __init__(self, audio):
        self.audio, self.started, self.level = audio, False, 0.0

    def start(self):
        self.started = True

    def snapshot(self):
        return self.audio

    def stop(self):
        return self.audio


class FakeASR:
    def __init__(self, reply):
        self.reply = reply

    def transcribe(self, audio, words=None):
        return self.reply


class EnergyVAD:
    """Speech = any non-zero sample. Enough to tell 'talking' from 'silence' in unit tests."""
    def speech_segments(self, audio):
        idx = np.flatnonzero(np.abs(audio) > 0)
        return [(int(idx[0]), int(idx[-1]) + 1)] if len(idx) else []


@pytest.fixture
def make_app(monkeypatch):
    """A Murmur instance with no menu bar, mic, model or real threads."""
    monkeypatch.setattr(app, "play", lambda *_: None)
    monkeypatch.setattr(app, "frontmost_app", lambda: "TestApp")
    # never touch the real focused field on this Mac
    monkeypatch.setattr(app.ax, "focused_element", lambda: None)
    monkeypatch.setattr(app.ax, "caret_rect", lambda el: None)
    monkeypatch.setattr(app.ax, "context", lambda el: (None, None))

    def build(audio, transcript="hello"):
        m = app.Murmur.__new__(app.Murmur)
        m.config = {"hotkey": "ctrl", "restore_clipboard": True, "streaming": False}
        m.hotkey = getattr(keyboard.Key, "ctrl")
        m.recorder = FakeRecorder(audio)
        m.state, m.recording, m.cancelled, m.target_app = "idle", False, False, None
        m.t_down, m.live = 0.0, None
        m.lock = threading.Lock()
        m.last_text = ""
        m.pasted = []
        m.insert = lambda text, *_: (m.pasted.append(text), (0.0, 0.0, "paste"))[1]
        m.focus, m.context, m.context_thread, m.caret, m.polisher = None, (None, None), None, None, None
        m.log = lambda *a, **k: None
        m.words = lambda: []
        m.asr, m.vad = FakeASR(transcript), EnergyVAD()
        return m

    class InlineThread:  # run process() synchronously so tests can see the paste
        def __init__(self, target, args=(), daemon=None, name=None):
            self.target, self.args = target, args

        def start(self):
            self.target(*self.args)

        def join(self, timeout=None):
            pass

    # Swap app.py's view of `threading` only; other libraries (e.g. the model downloader) keep real threads.
    fake_threading = mock.Mock(wraps=threading, Thread=InlineThread, Lock=threading.Lock)
    monkeypatch.setattr(app, "threading", fake_threading)
    return build


def hold(m, seconds, key=keyboard.Key.ctrl, during=()):
    """Press `key`, optionally press/release other keys, release after `seconds` of hold time."""
    m.on_press(key)
    for other in during:
        m.on_press(other)
        m.on_release(other)
    m.t_down -= seconds  # pretend the key went down `seconds` ago
    m.on_release(key)


def test_control_alone_does_dictate(make_app):
    """Positive control: plain hold + release with speech pastes."""
    m = make_app(np.ones(SR, dtype=np.float32) * 0.1)
    m.on_press(keyboard.Key.ctrl)
    assert m.state == "rec" and m.recorder.started
    m.t_down -= 1.0
    m.on_release(keyboard.Key.ctrl)
    assert m.pasted == ["Hello"] and m.state == "idle"


@pytest.mark.parametrize("other", [keyboard.KeyCode.from_char("c"), keyboard.Key.tab, keyboard.Key.shift, keyboard.Key.esc])
def test_section7_row7_ctrl_plus_other_key_cancels(make_app, other):
    m = make_app(np.ones(2 * SR, dtype=np.float32) * 0.1)
    hold(m, 2.0, during=[other])
    assert m.pasted == [] and m.state == "idle"


def test_right_control_does_not_trigger(make_app):
    """Guide §1: the hotkey is *Left* Control."""
    m = make_app(np.ones(SR, dtype=np.float32) * 0.1)
    hold(m, 1.0, key=keyboard.Key.ctrl_r)
    assert m.pasted == [] and not m.recorder.started


@pytest.mark.parametrize("seconds", [0.0, 0.1, 0.34])
def test_section7_row8_short_clip_pastes_nothing(make_app, seconds):
    # audio includes the 0.3 s pre-roll, so it's the *hold time* that must be checked
    m = make_app(np.ones(int((seconds + 0.3) * SR), dtype=np.float32) * 0.1)
    hold(m, seconds)
    assert m.pasted == [] and m.state == "idle"


def test_section7_row8_silence_pastes_nothing_unit(make_app):
    """Model stand-in that hallucinates exactly like Whisper did in the Phase 1 bench."""
    m = make_app(np.zeros(2 * SR, dtype=np.float32), transcript=" Thank you.")
    hold(m, 2.0)
    assert m.pasted == []


@pytest.mark.model
def test_section7_row8_silence_pastes_nothing(make_app):
    """Real VAD + the configured real model on silence and on low room noise."""
    pytest.importorskip("mlx")
    import asr as asr_backends
    from vad import VAD
    model = app.asr_model_name(app.load_json(app.CONFIG_PATH, {}))
    real_asr, real_vad = asr_backends.load(model), VAD()
    rng = np.random.default_rng(0)
    for audio in [np.zeros(2 * SR, np.float32), (rng.standard_normal(2 * SR) * 0.003).astype(np.float32)]:
        m = make_app(audio)
        m.asr, m.vad = real_asr, real_vad
        hold(m, 2.0)
        assert m.pasted == []


# 1×1 transparent PNG
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")


@pytest.fixture
def saved_clipboard():
    """Snapshot every item/type on the real clipboard and put it all back afterwards."""
    AppKit = pytest.importorskip("AppKit")
    pb = AppKit.NSPasteboard.generalPasteboard()
    snapshot = []
    for item in pb.pasteboardItems() or []:
        snapshot.append({t: item.dataForType_(t) for t in item.types()})
    yield pb, AppKit
    pb.clearContents()
    items = []
    for types in snapshot:
        it = AppKit.NSPasteboardItem.alloc().init()
        for t, data in types.items():
            if data is not None:
                it.setData_forType_(data, t)
        items.append(it)
    if items:
        pb.writeObjects_(items)


@pytest.mark.clipboard
def test_section7_row9_image_on_clipboard_survives(saved_clipboard, monkeypatch):
    pb, AppKit = saved_clipboard
    from Foundation import NSData
    pb.clearContents()
    pb.setData_forType_(NSData.dataWithBytes_length_(PNG, len(PNG)), AppKit.NSPasteboardTypePNG)

    m = app.Murmur.__new__(app.Murmur)
    m.config = {"restore_clipboard": True}
    m.kb = mock.MagicMock()  # no real ⌘V is sent
    monkeypatch.setattr(app.time, "sleep", lambda *_: None)
    m.insert("dictated text")

    data = pb.dataForType_(AppKit.NSPasteboardTypePNG)
    assert data is not None and bytes(data) == PNG
