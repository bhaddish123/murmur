"""Fixes for where the build departed from the guide: Settings window, Fn key, learn from corrections,
py2app data folder, shared single-instance lock."""
from unittest import mock

import pytest

from cleanup import learned_corrections

# ---- learn from corrections (weakness #9) --------------------------------------------


@pytest.mark.parametrize("typed, edited, expected", [
    ("I talked to Barekit Hedish about it.", "I talked to Bereket Haddish about it.",
     [("Barekit", "Bereket"), ("Hedish", "Haddish")]),
    ("we use app sec tools", "we use AppSec tools", [("app sec", "AppSec")]),
    ("ship murmur today", "ship Murmur today", [("murmur", "Murmur")]),
    ("worked with cloud code on it", "worked with Claude Code on it", [("cloud", "Claude"), ("code", "Code")]),
])
def test_learns_names_and_terms(typed, edited, expected):
    assert learned_corrections(typed, edited) == expected


@pytest.mark.parametrize("typed, edited", [
    ("That was good.", "That was great."),          # ordinary rewording: no capital, not a term
    ("Hello there friend", "Hi there friend"),       # capital only because it starts the sentence
    ("Done. barekit said hi", "Done. Bereket said hi"),  # same: sentence start proves nothing
    ("meet at five", "meet at 5"),                   # too short to be a term
    ("same text", "same text"),
    ("", "anything"),
])
def test_does_not_learn_ordinary_edits(typed, edited):
    assert learned_corrections(typed, edited) == []


def test_skips_words_already_known():
    assert learned_corrections("call Rami now", "call Rammy now", known=["Rammy"]) == []


app = pytest.importorskip("app")


def test_learn_pending_writes_dictionary(tmp_path, monkeypatch):
    d = tmp_path / "dictionary.json"
    d.write_text('{"words": ["Plaid"], "replace": {"get hub": "GitHub"}}')
    monkeypatch.setattr(app, "DICT_PATH", d)
    m = app.Murmur.__new__(app.Murmur)
    m.pending_learn = [("Barekit", "Bereket"), ("app sec", "AppSec")]
    m.learn_pending()
    import json
    data = json.loads(d.read_text())
    assert data["words"] == ["Plaid", "Bereket", "AppSec"]
    assert data["replace"] == {"get hub": "GitHub", "barekit": "Bereket", "app sec": "AppSec"}
    assert m.pending_learn == []


def test_learning_is_opt_in_by_default():
    assert app.Murmur.DEFAULTS["learn_corrections"] is False


# ---- Fn / Globe key -----------------------------------------------------------------

from fnkey import FN_MASK, fn_transition  # noqa: E402


@pytest.mark.parametrize("was, flags, expected", [
    (False, FN_MASK, ("down", True)),
    (True, 0, ("up", False)),
    (True, FN_MASK | 0x40000, (None, True)),   # Fn still held while Control changes
    (False, 0x40000, (None, False)),           # Control alone: not Fn
])
def test_fn_transitions(was, flags, expected):
    assert fn_transition(was, flags) == expected


def test_fn_hotkey_drives_dictation(monkeypatch):
    m = app.Murmur.__new__(app.Murmur)
    m.config, m.fn_listener, m.hint_item = {"hotkey": "fn"}, None, mock.Mock()
    started = []
    monkeypatch.setattr("fnkey.FnListener.start", lambda self: started.append(self))
    m.set_hotkey("fn")
    assert m.hotkey == app.FN_KEY and started and m.hint_item.title == "Hold Fn / 🌐 Globe to dictate"
    m.set_hotkey("ctrl")  # switching away stops the Fn tap
    assert m.fn_listener is None


# ---- Settings window --------------------------------------------------------------------

def test_every_settings_row_has_a_default():
    m = app.Murmur.__new__(app.Murmur)
    for row in m.settings_rows():
        assert row["key"] in app.Murmur.DEFAULTS, row["key"]


def test_apply_setting_saves_and_applies(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "CONFIG_PATH", tmp_path / "config.json")
    m = app.Murmur.__new__(app.Murmur)
    m.config, m.fn_listener, m.hint_item = {}, None, mock.Mock()
    m.apply_setting("hotkey", "alt_r")
    m.apply_setting("chat_no_period", False)
    import json
    from pynput import keyboard
    assert json.loads((tmp_path / "config.json").read_text()) == {"hotkey": "alt_r", "chat_no_period": False}
    assert m.hotkey == keyboard.Key.alt_r


def test_settings_window_builds_and_reports_changes():
    pytest.importorskip("AppKit")
    from AppKit import NSApplication
    NSApplication.sharedApplication()
    from settings import SettingsWindow
    m = app.Murmur.__new__(app.Murmur)
    changes = []
    w = SettingsWindow(m.settings_rows(), lambda k, v: changes.append((k, v)))
    w.sync({"hotkey": "fn", "history_days": 30, "pill": False}, app.Murmur.DEFAULTS)
    assert w.controls["hotkey"].titleOfSelectedItem() == "Fn / 🌐 Globe"
    assert w.controls["history_days"].titleOfSelectedItem() == "30 days"
    assert w.controls["pill"].state() == 0
    w.controls["learn_corrections"].performClick_(None)  # tick the box
    assert changes == [("learn_corrections", True)]
    assert not w.window.isVisible()  # never shown during tests


# ---- py2app data folder + shared lock ----------------------------------------------------

def test_source_runs_keep_data_in_project_folder():
    assert app.DATA == app.HERE


def test_lock_is_shared_by_every_copy():
    from pathlib import Path
    assert app.LOCK_PATH == Path.home() / "Library" / "Application Support" / "Murmur" / ".murmur.lock"
