"""Murmur — hold a key, talk, and the cleaned-up text is typed wherever your cursor is.

Runs fully on your Mac: MLX speech recognition (Parakeet or Whisper), Silero VAD, optional
local AI polish. No accounts, no API keys, no cost.
"""
import collections
import datetime
import fcntl
import json
import os
import re
import sys
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import rumps
import sounddevice as sd
from pynput import keyboard

import asr as asr_backends
import ax
import clipboard
import history
from cleanup import apply_context, chat_style, clean_text, learned_corrections
from stream import LiveTranscriber

HERE = Path(__file__).resolve().parent


def data_dir():
    """Where settings, dictionary and history live.

    Run from source (Terminal, or the launcher app): this project folder. Packaged with py2app:
    ~/Library/Application Support/Murmur, because a signed bundle must not change. The first run
    seeds it from the config.json / dictionary.json copied into the bundle at build time.
    """
    if not getattr(sys, "frozen", False):
        return HERE
    import shutil
    d = Path.home() / "Library" / "Application Support" / "Murmur"
    d.mkdir(parents=True, exist_ok=True)
    bundled = Path(os.environ.get("RESOURCEPATH", HERE))
    for name in ("config.json", "dictionary.json"):
        if not (d / name).exists() and (bundled / name).exists():
            shutil.copy(bundled / name, d / name)
    return d


DATA = data_dir()
CONFIG_PATH = DATA / "config.json"
DICT_PATH = DATA / "dictionary.json"
HISTORY_PATH = DATA / "history.jsonl"
# one lock for every copy (Terminal, launcher app, py2app app), so two can never paste twice
LOCK_PATH = Path.home() / "Library" / "Application Support" / "Murmur" / ".murmur.lock"

HOTKEYS = {"ctrl": "Left Control", "alt_r": "Right ⌥ Option", "cmd_r": "Right ⌘ Command",
           "ctrl_r": "Right Control", "f13": "F13", "fn": "Fn / 🌐 Globe"}
FN_KEY = "fn"  # stands in for a pynput key: the Fn key is seen by fnkey.FnListener instead
MODELS = {"mlx-community/parakeet-tdt-0.6b-v2": "Parakeet (fast, English)",
          "mlx-community/whisper-large-v3-turbo": "Whisper turbo (multilingual, slower)"}
HISTORY_CHOICES = {0: "Off", 1: "1 day", 7: "7 days", 30: "30 days", -1: "Forever"}
# Keeping a Bluetooth headset's mic open switches it to low-quality call audio for as long as
# Murmur runs, so with these the mic is only opened while the hotkey is held.
BLUETOOTH_MIC = re.compile(r"airpods|beats|bluetooth|buds|bose|jabra|sony wh|sony wf|headset", re.I)

SAMPLE_RATE = 16000
MIN_SECONDS = 0.35

ICON_IDLE = "🎙"
ICON_REC = "🔴"
ICON_BUSY = "⏳"


def load_json(path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def frontmost_window_owner():
    """Owner of the top normal on-screen window: always live, needs no permission."""
    try:
        from Quartz import (CGWindowListCopyWindowInfo, kCGNullWindowID,
                            kCGWindowListExcludeDesktopElements, kCGWindowListOptionOnScreenOnly)
        windows = CGWindowListCopyWindowInfo(
            kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements, kCGNullWindowID)
        for w in windows or []:
            if w.get("kCGWindowLayer") == 0 and w.get("kCGWindowOwnerName") not in (None, "Murmur", "Python"):
                return str(w["kCGWindowOwnerName"])
    except Exception:
        pass
    return None


def frontmost_app():
    # NSWorkspace.frontmostApplication goes stale when read off the main thread (it reported
    # "loginwindow" for every dictation), so ask Accessibility first.
    name = ax.focused_app_name() or frontmost_window_owner()
    if name:
        return name
    try:
        from AppKit import NSWorkspace
        return NSWorkspace.sharedWorkspace().frontmostApplication().localizedName()
    except Exception:
        return None


def single_instance():
    """Exit if another Murmur (Terminal or Murmur.app) is already running from this folder."""
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(LOCK_PATH, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("Murmur is already running.")
        sys.exit(0)
    os.ftruncate(fd, 0)
    os.write(fd, str(os.getpid()).encode())
    return fd  # keep open: the lock lives as long as the process


def nightly_due(now: datetime.datetime, last_run: str | None, hour: int) -> bool:
    """Pure: run today's review once it's past `hour`, if it hasn't run today (catches up after sleep)."""
    return now.hour >= hour and last_run != now.date().isoformat()


def default_input_name():
    try:
        return sd.query_devices(kind="input")["name"]
    except Exception:
        return ""


def play(sound):
    path = f"/System/Library/Sounds/{sound}.aiff"
    if os.path.exists(path):
        subprocess.Popen(["afplay", "-v", "0.4", path])


# Apps whose AX text length can lag behind a paste (web/Electron views) or that aren't text
# fields (terminals): never insert via AX there, or a slow paste could end up inserted twice.
NO_AX_FALLBACK = {
    "Google Chrome", "Safari", "Arc", "Firefox", "Brave Browser", "Microsoft Edge", "Slack", "Discord",
    "Code", "Visual Studio Code", "Cursor", "Notion", "Obsidian", "WhatsApp", "Terminal", "iTerm2",
    "Warp", "Ghostty", "Claude", "ChatGPT", "Spotify", "Zed",
}
PASTE_DETECT_S = 0.6    # how long to watch the field for the paste to land
PASTE_FALLBACK_S = 0.25  # wait before restoring when the field can't be watched


def asr_model_name(config):
    return config.get("asr_model") or config.get("whisper_model", "mlx-community/whisper-large-v3-turbo")


def ms(a, b):
    return round((b - a) * 1000)


class Recorder:
    """Microphone capture.

    warm=True keeps the stream open while Murmur runs and holds the last `preroll_s` of audio
    in a ring buffer; start() prepends it, so the first syllable is never clipped. Nothing is
    kept beyond that ring until the hotkey is down, and audio is never written to disk.
    warm=False opens the mic on key-down, like v0.1.
    """
    BLOCK = 512  # 32 ms at 16 kHz

    def __init__(self, warm=True, preroll_s=0.3):
        self.warm = warm
        self.ring = collections.deque(maxlen=max(1, round(preroll_s * SAMPLE_RATE / self.BLOCK)))
        self.chunks, self.recording, self.stream = [], False, None
        self.last_callback, self.level = 0.0, 0.0
        self.lock = threading.Lock()

    def _callback(self, data, frames, time_info, status):
        block = data[:, 0].copy()
        self.last_callback = time.monotonic()
        self.level = float(np.sqrt(np.mean(block ** 2)))
        with self.lock:
            (self.chunks if self.recording else self.ring).append(block)

    def _open(self):
        self.stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                     blocksize=self.BLOCK, callback=self._callback)
        self.stream.start()
        self.last_callback = time.monotonic()

    def _close(self):
        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None

    def open(self):
        if self.warm and BLUETOOTH_MIC.search(default_input_name()):
            print("Bluetooth mic is the default input: opening it only while the hotkey is held.")
            self.warm = False
        if self.warm:
            self._open()

    def _healthy(self):
        return self.stream is not None and self.stream.active and time.monotonic() - self.last_callback < 1.0

    def start(self):
        if not self.warm:
            self._open()
        elif not self._healthy():
            # stream died (mic unplugged, AirPods switched): rescan devices and reopen
            self._close()
            sd._terminate()
            sd._initialize()
            self._open()
        with self.lock:
            self.chunks = list(self.ring)
            self.ring.clear()
            self.recording = True

    def snapshot(self):
        with self.lock:
            chunks = list(self.chunks)
        return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)

    def stop(self):
        with self.lock:
            self.recording = False
            chunks, self.chunks = self.chunks, []
        if not self.warm:
            self._close()
        return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


class Murmur(rumps.App):
    def __init__(self):
        super().__init__("Murmur", title=ICON_BUSY, quit_button=None)
        self.config = load_json(CONFIG_PATH, {})
        self.hotkey, self.fn_listener = None, None
        self.model = asr_model_name(self.config)
        self.recorder = Recorder(warm=self.config.get("warm_mic", True),
                                 preroll_s=self.config.get("preroll_s", 0.3))
        self.kb = keyboard.Controller()
        self.state = "loading"
        self.recording = False
        self.cancelled = False
        self.target_app = None
        self.t_down = 0.0
        self.asr = self.vad = self.live = self.polisher = self.disfluency = None
        self.focus, self.context, self.context_thread = None, (None, None), None
        self.lock = threading.Lock()

        self.caret, self.pill = None, None
        self.pending_learn, self.shown_learn = [], None
        self.last_text = ""
        self.hint_item = rumps.MenuItem(self.hint())
        self.last_item = rumps.MenuItem("Last: —")
        self.settings_window = None
        self.learn_item = rumps.MenuItem("Learn", callback=self.learn_pending)
        self.dismiss_item = rumps.MenuItem("Not now", callback=self.dismiss_pending)
        self.menu = [
            self.hint_item,
            self.learn_item,
            self.dismiss_item,
            None,
            self.last_item,
            rumps.MenuItem("Copy last again", callback=self.copy_last),
            None,
            rumps.MenuItem("Settings…", callback=self.open_settings),
            rumps.MenuItem("Edit dictionary…", callback=lambda _: subprocess.run(["open", "-t", str(DICT_PATH)])),
            rumps.MenuItem("Open history", callback=lambda _: subprocess.run(["open", "-t", str(HISTORY_PATH)])),
            None,
            rumps.MenuItem("Quit Murmur", callback=rumps.quit_application),
        ]
        history.enforce(HISTORY_PATH, self.config.get("history_days", 7))

        # UI updates only on the main thread
        rumps.Timer(self.refresh_icon, 0.05).start()
        rumps.Timer(lambda _: history.enforce(HISTORY_PATH, self.config.get("history_days", 7)), 3600).start()
        rumps.Timer(self.maybe_run_nightly, 600).start()
        threading.Thread(target=self.warm_up, daemon=True).start()
        keyboard.Listener(on_press=self.on_press, on_release=self.on_release, daemon=True).start()
        self.set_hotkey(self.config.get("hotkey", "ctrl"))

    # ---- UI -------------------------------------------------------------
    def refresh_icon(self, _):
        self.title = {"idle": ICON_IDLE, "rec": ICON_REC}.get(self.state, ICON_BUSY)
        if self.last_text:
            short = self.last_text.replace("\n", " ")
            self.last_item.title = "Last: " + (short[:40] + "…" if len(short) > 40 else short)
        self.refresh_pill()
        if self.pending_learn != self.shown_learn:  # menu changes only on the main thread
            self.shown_learn = list(self.pending_learn)
            pairs = ", ".join(f"{h} → {f}" for h, f in self.pending_learn)
            self.learn_item.title = f"Add to dictionary: {pairs}"
            for item in (self.learn_item, self.dismiss_item):
                item._menuitem.setHidden_(not self.pending_learn)

    def refresh_pill(self):
        if not self.config.get("pill", True):
            return
        try:
            if self.pill is None:
                from pill import Pill
                self.pill = Pill()
            if self.state == "rec" and not self.cancelled:
                if not self.pill.visible:
                    self.pill.show(self.caret)
                self.pill.update(self.recorder.level, time.perf_counter() - self.t_down)
            elif self.state == "busy" and self.pill.visible:
                self.pill.update(0, 0, mode="busy")
            else:
                self.pill.hide()
        except Exception as e:
            print("Pill disabled:", e)
            self.config["pill"] = False

    # ---- settings ---------------------------------------------------------
    def hint(self):
        return f"Hold {HOTKEYS.get(self.config.get('hotkey', 'ctrl'), self.config.get('hotkey'))} to dictate"

    def save_config(self):
        CONFIG_PATH.write_text(json.dumps(self.config, indent=2) + "\n")

    # one table drives the Settings window; DEFAULTS mirror what the code assumes when a key is missing
    DEFAULTS = {"hotkey": "ctrl", "asr_model": "mlx-community/parakeet-tdt-0.6b-v2", "llm_cleanup": False,
                "use_context": True, "chat_no_period": True, "learn_corrections": False, "pill": True,
                "warm_mic": True, "history_days": 7, "remove_disfluencies": False,
                "nightly_review": True, "nightly_hour": 3}

    def settings_rows(self):
        return [
            {"key": "hotkey", "label": "Hotkey", "kind": "choice", "choices": HOTKEYS,
             "note": "For Fn / Globe, set Keyboard → “Press 🌐 key to” → Do Nothing."},
            {"key": "asr_model", "label": "Speech model", "kind": "choice", "choices": MODELS},
            {"key": "history_days", "label": "Keep history", "kind": "choice", "choices": HISTORY_CHOICES,
             "note": "Text and timings only, never audio. Readable only by you."},
            {"key": "use_context", "label": "Use text around the cursor", "kind": "toggle"},
            {"key": "chat_no_period", "label": "No final period in chat apps", "kind": "toggle"},
            {"key": "learn_corrections", "label": "Learn from my corrections", "kind": "toggle",
             "note": "Offers names you fix right after a dictation as dictionary entries."},
            {"key": "pill", "label": "Floating recording pill", "kind": "toggle"},
            {"key": "warm_mic", "label": "Keep mic warm (no clipped first word)", "kind": "toggle",
             "note": "The orange mic dot stays on; nothing past 0.3 s is kept until you hold the key."},
            {"key": "remove_disfluencies", "label": "Remove restarts and fillers (Clausa)", "kind": "toggle",
             "note": "“I measured the audited” → “I audited”. ~1.1 GB download, ~1 GB RAM."},
            {"key": "llm_cleanup", "label": "Polish with local AI (slow, see BENCHMARKS.md)", "kind": "toggle"},
            {"key": "nightly_review", "label": "Nightly review by Claude", "kind": "toggle",
             "note": "Daily at 3 AM: fixes what your dictations reveal. Sends that day's text to Anthropic."},
        ]

    # ---- nightly review ---------------------------------------------------
    def maybe_run_nightly(self, _=None):
        """Started from Murmur itself: a job launched by the system can't read ~/Downloads (macOS
        privacy), but a child of Murmur.app inherits the app's access."""
        if not self.config.get("nightly_review", True) or getattr(sys, "frozen", False):
            return
        marker = DATA / ".nightly_last_run"
        last = marker.read_text().strip() if marker.exists() else None
        now = datetime.datetime.now()
        if not nightly_due(now, last, int(self.config.get("nightly_hour", 3))):
            return
        marker.write_text(now.date().isoformat())
        log = open(Path.home() / "Library" / "Logs" / "Murmur-nightly.log", "a")
        log.write(f"\n=== {now:%Y-%m-%d %H:%M} nightly review (started by Murmur) ===\n")
        log.flush()
        # its own session, so restarting Murmur at the end doesn't kill the review mid-way
        subprocess.Popen([str(HERE / "macos" / "nightly.sh")], cwd=HERE, stdout=log, stderr=log,
                         start_new_session=True)

    def open_settings(self, _=None):
        if self.settings_window is None:
            from settings import SettingsWindow
            self.settings_window = SettingsWindow(self.settings_rows(), self.apply_setting)
        self.settings_window.show(self.config, self.DEFAULTS)

    def apply_setting(self, key, value):
        """Save one setting and make it take effect now."""
        self.config[key] = value
        self.save_config()
        if key == "hotkey":
            self.set_hotkey(value)
        elif key == "asr_model":
            self.set_model(value)
        elif key == "history_days":
            history.enforce(HISTORY_PATH, value)
        elif key == "warm_mic":
            self.recorder._close()
            self.recorder.warm = bool(value)
            self.recorder.open()
        elif key == "remove_disfluencies" and value and self.disfluency is None:
            threading.Thread(target=self.load_disfluency, daemon=True).start()
        elif key == "llm_cleanup" and value and self.polisher is None:
            threading.Thread(target=self.load_polisher, daemon=True).start()

    def set_hotkey(self, name):
        if self.fn_listener is not None:
            self.fn_listener.stop()
            self.fn_listener = None
        if name == FN_KEY:
            from fnkey import FnListener
            self.hotkey = FN_KEY
            self.fn_listener = FnListener(lambda: self.on_press(FN_KEY), lambda: self.on_release(FN_KEY))
            self.fn_listener.start()
        else:
            self.hotkey = getattr(keyboard.Key, name)
        self.hint_item.title = self.hint()

    def set_model(self, name):
        def reload():
            self.state = "loading"
            try:
                self.asr = asr_backends.load(name, self.config.get("language", "en"))
                self.asr.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32) + 1e-4, self.words())
                self.model = name
            except Exception as e:
                print("Couldn't load", name, e)
                play("Basso")
            self.state = "idle"
            play("Pop")
        threading.Thread(target=reload, daemon=True).start()

    def copy_last(self, _):
        if self.last_text:
            clipboard.write_text(self.last_text, transient=False)

    # ---- model ----------------------------------------------------------
    def words(self):
        return list(load_json(DICT_PATH, {}).get("words", []))

    def new_transcriber(self):
        return LiveTranscriber(self.asr, self.vad, self.recorder.snapshot, self.words())

    def warm_up(self):
        try:
            from vad import VAD
            self.vad = VAD()
            self.asr = asr_backends.load(self.model, self.config.get("language", "en"))
            # one real call compiles the GPU kernels so the first dictation isn't slow
            self.asr.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32) + 1e-4, self.words())
            self.recorder.open()
        except Exception as e:
            print("Model warm-up failed:", e)
        if self.config.get("llm_cleanup"):
            self.load_polisher()
        if self.config.get("remove_disfluencies"):
            self.load_disfluency()
        self.state = "idle"
        play("Pop")
        print("Murmur ready. Hold your hotkey and talk.")

    def load_disfluency(self):
        """Clausa restart/filler detector (downloaded once from Hugging Face on first use)."""
        try:
            from disfluency import Disfluency
            self.disfluency = Disfluency()
        except Exception as e:
            print("Restart/filler model failed to load; skipping that step:", e)

    def load_polisher(self):
        """mlx-lm model for the optional polish (downloaded once from Hugging Face on first use)."""
        try:
            from polish import DEFAULT_MODEL, Polisher
            p = Polisher(self.config.get("polish_model", DEFAULT_MODEL),
                         budget_s=self.config.get("polish_budget_ms", 400) / 1000)
            p.warm()
            self.polisher = p
        except Exception as e:
            print("Polish model failed to load; using rule-based cleanup only:", e)

    # ---- cursor context -------------------------------------------------
    def read_focus(self):
        """Runs at key-down, off the hotkey thread: the focused field and the text around the cursor."""
        self.focus = ax.focused_element()
        self.caret = ax.caret_rect(self.focus)
        self.context = ax.context(self.focus) if self.config.get("use_context", True) else (None, None)

    # ---- hotkey ---------------------------------------------------------
    def on_press(self, key):
        if key == self.hotkey:
            with self.lock:
                if self.recording or self.state != "idle":
                    return
                self.recording, self.cancelled = True, False
                self.t_down = time.perf_counter()
                self.target_app = frontmost_app()
                self.focus, self.context, self.caret = None, (None, None), None
                self.context_thread = threading.Thread(target=self.read_focus, daemon=True)
                self.context_thread.start()
                try:
                    self.recorder.start()
                except Exception as e:
                    print("Microphone error:", e)
                    self.recording = False
                    return
                self.live = self.new_transcriber()
                if self.config.get("streaming", True):
                    self.live.start()
                self.state = "rec"
            play("Tink")
        elif self.recording:
            # hotkey used as a modifier (e.g. ⌥+letter): don't dictate
            self.cancelled = True

    def on_release(self, key):
        if key != self.hotkey:
            return
        t_keyup = time.perf_counter()
        with self.lock:
            if not self.recording:
                return
            self.recording = False
            audio = self.recorder.stop()
            live, self.live = self.live, None
            # held time, not audio length: the pre-roll makes every clip ≥ 0.3 s
            if self.cancelled or t_keyup - self.t_down < MIN_SECONDS:
                if live:
                    live.cancel()
                self.state = "idle"
                return
            self.state = "busy"
        threading.Thread(target=self.process, args=(audio, self.target_app, t_keyup, live), daemon=True).start()

    # ---- pipeline -------------------------------------------------------
    def process(self, audio, app_name, t_keyup=None, live=None):
        t0 = time.time()
        t_audio = time.perf_counter()  # audio ready (mic stream closed)
        t_keyup = t_keyup or t_audio
        try:
            # streaming chunks were transcribed during speech; this waits for them and does the tail
            raw = (live or self.new_transcriber()).finish(audio)
            t_asr = time.perf_counter()
            data = load_json(DICT_PATH, {})
            removed = []
            to_clean = raw
            if raw and self.config.get("remove_disfluencies") and self.disfluency:
                try:
                    to_clean, removed = self.disfluency.clean(raw, data.get("words", []))
                except Exception as e:
                    print("Restart/filler step skipped:", e)
            text = clean_text(to_clean, data.get("replace", {}))
            t_clean = time.perf_counter()
            polish_status = None
            if text and self.config.get("llm_cleanup") and self.polisher:
                text = self.polisher.polish(text, app_name)
                polish_status = self.polisher.last_status
            t_polish = time.perf_counter()
            if self.context_thread:
                self.context_thread.join(timeout=0.2)  # normally finished long ago
            before, after = self.context
            text = apply_context(text, before, after, keep_words=data.get("words", []))
            if self.config.get("chat_no_period", True):
                text = chat_style(text, app_name)
            if text.strip():
                t_paste, t_restore, method = self.insert(text, self.focus, app_name)
                self.last_text = text
                stages = {"audio": ms(t_keyup, t_audio), "asr": ms(t_audio, t_asr),
                          "cleanup": ms(t_asr, t_clean), "polish": ms(t_clean, t_polish),
                          "paste": ms(t_polish, t_paste), "restore": ms(t_paste, t_restore)}
                self.log(raw, text, app_name, time.time() - t0, len(audio) / SAMPLE_RATE,
                         stages, ms(t_keyup, t_paste),
                         extra={"insert": method, "polish": polish_status, "context": before is not None,
                                **({"disfluent_removed": removed} if removed else {})})
        except Exception as e:
            print("Error:", e)
            play("Basso")
        finally:
            self.state = "idle"

    def insert(self, text, focus=None, app_name=None):
        """Paste `text` into the focused app, then put the user's clipboard back exactly as it was.

        1. Snapshot every clipboard item/type, write our text (marked transient), send ⌘V.
        2. If the field exposes its length via AX, watch it until the paste lands; otherwise wait a
           short fixed time.
        3. If the field is watchable and the paste never landed, insert via AX instead.
        4. Restore the snapshot, unless something else wrote to the clipboard meanwhile.
        Returns (⌘V sent, restore done, method) with perf_counter times.
        """
        restore = self.config.get("restore_clipboard", True)
        saved = clipboard.snapshot() if restore else None
        try:
            before = (ax.char_count(focus), ax.selected_range(focus)) if focus is not None else (None, None)
        except Exception:
            before = (None, None)  # AX trouble must never block the paste
        ours = clipboard.write_text(text)
        time.sleep(0.01)
        with self.kb.pressed(keyboard.Key.cmd):
            self.kb.press("v")
            self.kb.release("v")
        t_paste = time.perf_counter()
        method = "paste"
        if before[0] is not None:
            deadline = t_paste + PASTE_DETECT_S
            landed = False
            while time.perf_counter() < deadline:
                try:
                    now = (ax.char_count(focus), ax.selected_range(focus))
                except Exception:
                    now = before
                if now != before:
                    landed = True
                    break
                time.sleep(0.015)
            if not landed:
                method = "paste-unconfirmed"
                if self.config.get("ax_fallback", True) and app_name not in NO_AX_FALLBACK:
                    if ax.insert_text(focus, text):
                        method = "ax"
        else:
            time.sleep(PASTE_FALLBACK_S)
        if saved is not None and clipboard.change_count() == ours:
            clipboard.restore(saved)
        if method in ("paste", "ax") and before[1] is not None and self.config.get("learn_corrections", False):
            threading.Thread(target=self.watch_for_corrections, args=(focus, text, before[1][0]),
                             daemon=True).start()
        return t_paste, time.perf_counter(), method

    # ---- learn from corrections (weakness #9, opt-in) --------------------
    def watch_for_corrections(self, focus, text, loc, settle_s=4.0, max_s=30.0):
        """Watch where `text` was pasted. When the user stops editing it, offer any names or terms
        they fixed as dictionary entries. Reads only that span of the field, never stores it."""
        try:
            base = ax.char_count(focus)
            if base is None:
                return
            last, last_change, t0 = text, time.monotonic(), time.monotonic()
            while time.monotonic() - t0 < max_s:
                time.sleep(1.0)
                n = ax.char_count(focus)
                if n is None:
                    return
                span = ax.string_for_range(focus, loc, max(0, len(text) + (n - base)))
                if span is None:
                    return
                if span != last:
                    last, last_change = span, time.monotonic()
                elif last != text and time.monotonic() - last_change >= settle_s:
                    break
            if last == text:
                return
            known = load_json(DICT_PATH, {}).get("words", [])
            found = learned_corrections(text, last, known)
            if found:
                self.pending_learn = found
                play("Glass")
        except Exception as e:
            print("Correction watcher stopped:", e)

    def learn_pending(self, _=None):
        found, self.pending_learn = self.pending_learn, []
        data = load_json(DICT_PATH, {"words": [], "replace": {}})
        data.setdefault("words", []), data.setdefault("replace", {})
        for heard, fixed in found:
            if fixed not in data["words"]:
                data["words"].append(fixed)
            data["replace"][heard.lower()] = fixed
        DICT_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    def dismiss_pending(self, _=None):
        self.pending_learn = []

    def log(self, raw, text, app_name, secs, audio_secs, stages=None, e2e=None, extra=None):
        # latency_s: same meaning as before (pipeline start → clipboard restored), kept for old entries.
        # e2e_ms: key release → ⌘V sent, i.e. what the user feels. stages_ms breaks it down.
        entry = {"time": datetime.datetime.now().isoformat(timespec="seconds"), "app": app_name,
                 "audio_s": round(audio_secs, 1), "latency_s": round(secs, 2),
                 "e2e_ms": e2e, "stages_ms": stages, **(extra or {}), "raw": raw.strip(), "text": text}
        history.append(HISTORY_PATH, entry, self.config.get("history_days", 7))
        print(f"[{e2e} ms after release] {text}")


def selftest():
    """`Murmur --selftest`: prove a build works with no GUI, mic or permissions: load every model,
    transcribe a bundled clip (or a tone), clean the text, report. Exit code 0 = pass."""
    import wave
    t0 = time.perf_counter()
    from vad import VAD
    import ax  # noqa: F401  (pyobjc frameworks load)
    import clipboard  # noqa: F401
    import fnkey  # noqa: F401
    import pill  # noqa: F401
    import settings  # noqa: F401
    config = load_json(CONFIG_PATH, {})
    model = asr_model_name(config)
    vad, asr = VAD(), asr_backends.load(model, config.get("language", "en"))
    args = [a for a in sys.argv[1:] if a.endswith(".wav")]
    clip = Path(args[0]) if args else HERE / "bench" / "clips" / "medium_10s.wav"
    if clip.exists():
        with wave.open(str(clip)) as w:
            audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    else:  # inside a bundle there are no bench clips: a near-silent tone still exercises the whole path
        audio = (np.sin(np.arange(SAMPLE_RATE * 2) / 8) * 1e-3).astype(np.float32)
    words = load_json(DICT_PATH, {}).get("words", [])
    raw = LiveTranscriber(asr, vad, None, words).finish(audio)
    text = clean_text(raw, load_json(DICT_PATH, {}).get("replace", {}))
    print(f"selftest ok: data={DATA} model={model} frozen={getattr(sys, 'frozen', False)} "
          f"{(time.perf_counter() - t0):.1f}s text={text!r}")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
        sys.exit(0)
    _lock = single_instance()
    from AppKit import NSApplication, NSApplicationActivationPolicyAccessory
    NSApplication.sharedApplication().setActivationPolicy_(NSApplicationActivationPolicyAccessory)  # no Dock icon
    Murmur().run()
