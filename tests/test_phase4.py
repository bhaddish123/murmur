"""Phase 4: history retention + permissions, single instance, settings, Bluetooth warm-mic guard."""
import datetime
import json
import os
import stat
import subprocess
import sys
import textwrap

import pytest

import history

NOW = datetime.datetime(2026, 11, 14, 12, 0, 0)


def line(days_ago, text="hi"):
    t = (NOW - datetime.timedelta(days=days_ago)).isoformat(timespec="seconds")
    return json.dumps({"time": t, "text": text}) + "\n"


def test_prune_keeps_window():
    lines = [line(10, "old"), line(8, "old"), line(6, "new"), line(0, "new")]
    kept = history.prune_lines(lines, NOW, 7)
    assert [json.loads(x)["text"] for x in kept] == ["new", "new"]


def test_prune_forever_keeps_all():
    lines = [line(400), line(0)]
    assert history.prune_lines(lines, NOW, -1) == lines


def test_prune_drops_malformed():
    assert history.prune_lines(["not json\n", line(0)], NOW, 7) == [line(0)]


def test_enforce_rewrites_and_sets_600(tmp_path):
    p = tmp_path / "history.jsonl"
    p.write_text(line(30) + line(1))
    os.chmod(p, 0o644)
    history.enforce(p, 7, now=NOW)
    assert p.read_text() == line(1)
    assert stat.S_IMODE(p.stat().st_mode) == 0o600


def test_append_creates_private_file(tmp_path):
    p = tmp_path / "history.jsonl"
    assert history.append(p, {"time": NOW.isoformat(), "text": "x"}, 7)
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
    assert json.loads(p.read_text())["text"] == "x"


def test_history_off_writes_nothing(tmp_path):
    p = tmp_path / "history.jsonl"
    assert history.append(p, {"time": NOW.isoformat(), "text": "secret"}, 0) is False
    assert not p.exists()


def test_log_never_contains_audio(tmp_path, monkeypatch):
    app = pytest.importorskip("app")
    monkeypatch.setattr(app, "HISTORY_PATH", tmp_path / "h.jsonl")
    m = app.Murmur.__new__(app.Murmur)
    m.config = {"history_days": 7}
    m.log("raw", "text", "Notes", 1.0, 2.0, {"asr": 1}, 100, extra={"insert": "paste"})
    entry = json.loads((tmp_path / "h.jsonl").read_text())
    assert set(entry) == {"time", "app", "audio_s", "latency_s", "e2e_ms", "stages_ms", "insert", "raw", "text"}


# ---- single instance -----------------------------------------------------------

def test_second_instance_exits(tmp_path):
    """Two processes take the lock; the second must exit immediately with 'already running'."""
    pytest.importorskip("app")
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    code = textwrap.dedent(f"""
        import sys, time; sys.path.insert(0, {here!r})
        import app
        app.LOCK_PATH = __import__("pathlib").Path({str(tmp_path / "lock")!r})
        fd = app.single_instance()
        print("got lock", flush=True)
        time.sleep(float(sys.argv[1]))
    """)
    first = subprocess.Popen([sys.executable, "-c", code, "600"], stdout=subprocess.PIPE, text=True)
    assert first.stdout.readline().strip() == "got lock"
    second = subprocess.run([sys.executable, "-c", code, "0"], capture_output=True, text=True, timeout=60)
    first.kill()
    assert "already running" in second.stdout and "got lock" not in second.stdout
    assert (tmp_path / "lock").read_text() == str(first.pid)


# ---- Bluetooth guard / settings ---------------------------------------------------

@pytest.mark.parametrize("name, bt", [
    ("Sam’s AirPods Pro", True), ("Bose QC45", True), ("MacBook Air Microphone", False),
    ("External Microphone", False), ("Jabra Evolve2", True),
])
def test_bluetooth_mic_detection(name, bt):
    app = pytest.importorskip("app")
    assert bool(app.BLUETOOTH_MIC.search(name)) == bt


def test_bluetooth_default_input_disables_warm_mic(monkeypatch):
    app = pytest.importorskip("app")
    monkeypatch.setattr(app, "default_input_name", lambda: "AirPods Pro")
    rec = app.Recorder(warm=True)
    opened = []
    monkeypatch.setattr(rec, "_open", lambda: opened.append(1))
    rec.open()
    assert rec.warm is False and opened == []


def test_every_hotkey_choice_exists_in_pynput():
    app = pytest.importorskip("app")
    from pynput import keyboard
    for name in app.HOTKEYS:
        if name != app.FN_KEY:  # Fn is handled by fnkey.FnListener, not pynput
            assert hasattr(keyboard.Key, name), name


def test_hint_matches_config():
    """Phase 1 found the menu said 'Right ⌥ Option' while the hotkey was Control."""
    app = pytest.importorskip("app")
    m = app.Murmur.__new__(app.Murmur)
    m.config = {"hotkey": "ctrl"}
    assert m.hint() == "Hold Left Control to dictate"


def test_frontmost_app_never_uses_stale_workspace_first(monkeypatch):
    """Regression: NSWorkspace reported 'loginwindow' for every dictation in the running app."""
    app = pytest.importorskip("app")
    monkeypatch.setattr(app.ax, "focused_app_name", lambda: None)
    monkeypatch.setattr(app, "frontmost_window_owner", lambda: "Slack")
    assert app.frontmost_app() == "Slack"
    monkeypatch.setattr(app.ax, "focused_app_name", lambda: "Notes")
    assert app.frontmost_app() == "Notes"


# ---- nightly review is started by Murmur (a launchd job can't read ~/Downloads) ----------

import datetime as _dt  # noqa: E402


@pytest.mark.parametrize("now, last, due", [
    (_dt.datetime(2026, 11, 15, 2, 59), "2026-11-14", False),   # before 3 AM
    (_dt.datetime(2026, 11, 15, 3, 0), "2026-11-14", True),
    (_dt.datetime(2026, 11, 15, 9, 30), "2026-11-14", True),    # Mac was asleep at 3: catch up on wake
    (_dt.datetime(2026, 11, 15, 9, 30), "2026-11-15", False),   # already ran today
    (_dt.datetime(2026, 11, 15, 4, 0), None, True),             # first ever
])
def test_nightly_due(now, last, due):
    app = pytest.importorskip("app")
    assert app.nightly_due(now, last, 3) is due


def test_nightly_starts_detached_and_once_per_day(tmp_path, monkeypatch):
    app = pytest.importorskip("app")
    from unittest import mock
    monkeypatch.setattr(app, "DATA", tmp_path)
    monkeypatch.setattr(app.Path, "home", lambda: tmp_path)
    (tmp_path / "Library" / "Logs").mkdir(parents=True)
    popen = mock.Mock()
    monkeypatch.setattr(app.subprocess, "Popen", popen)
    m = app.Murmur.__new__(app.Murmur)
    m.config = {"nightly_review": True, "nightly_hour": 0}
    m.maybe_run_nightly()
    m.maybe_run_nightly()
    assert popen.call_count == 1 and popen.call_args.kwargs["start_new_session"] is True
    m.config["nightly_review"] = False
    (tmp_path / ".nightly_last_run").write_text("2000-01-01")
    m.maybe_run_nightly()
    assert popen.call_count == 1
