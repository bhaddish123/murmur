"""Fn / Globe key as the dictation hotkey (guide Phase 4, optional).

pynput can't see Fn: it only changes a modifier flag. A listen-only CGEventTap on flagsChanged
sees it, using the Input Monitoring permission Murmur already has. For Fn to reach Murmur and not
open the emoji picker, set System Settings → Keyboard → "Press 🌐 key to" → "Do Nothing".
"""
import threading

FN_MASK = 0x800000  # kCGEventFlagMaskSecondaryFn


def fn_transition(was_down: bool, flags: int):
    """Pure: ("down" | "up" | None, is_down_now) for a flagsChanged event's flags."""
    down = bool(flags & FN_MASK)
    if down and not was_down:
        return "down", True
    if was_down and not down:
        return "up", False
    return None, down


class FnListener:
    def __init__(self, on_down, on_up):
        self.on_down, self.on_up = on_down, on_up
        self.down = False
        self.loop = self.tap = None
        self.thread = None

    def _callback(self, proxy, event_type, event, refcon):
        import Quartz
        if event_type in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
            Quartz.CGEventTapEnable(self.tap, True)  # macOS turns slow taps off; turn it back on
            return event
        change, self.down = fn_transition(self.down, Quartz.CGEventGetFlags(event))
        try:
            if change == "down":
                self.on_down()
            elif change == "up":
                self.on_up()
        except Exception as e:
            print("Fn key handler failed:", e)
        return event

    def _run(self):
        import Quartz
        self.tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap, Quartz.kCGHeadInsertEventTap, Quartz.kCGEventTapOptionListenOnly,
            Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged), self._callback, None)
        if self.tap is None:
            print("Fn key: event tap refused (Input Monitoring permission missing?)")
            return
        source = Quartz.CFMachPortCreateRunLoopSource(None, self.tap, 0)
        self.loop = Quartz.CFRunLoopGetCurrent()
        Quartz.CFRunLoopAddSource(self.loop, source, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(self.tap, True)
        Quartz.CFRunLoopRun()

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, daemon=True, name="murmur-fn")
            self.thread.start()

    def stop(self):
        import Quartz
        if self.loop is not None:
            Quartz.CFRunLoopStop(self.loop)
        if self.tap is not None:
            Quartz.CGEventTapEnable(self.tap, False)
        self.loop = self.tap = self.thread = None
        self.down = False
