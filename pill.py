"""Small floating "recording pill": live level bars + timer, shown near the text cursor.

Non-activating, click-through panel on every Space, so it never steals focus from the app
you're dictating into. All methods must be called on the main thread (rumps.Timer does that).
"""
import objc
from AppKit import (
    NSBackingStoreBuffered,
    NSBezierPath,
    NSColor,
    NSEvent,
    NSFont,
    NSFontAttributeName,
    NSForegroundColorAttributeName,
    NSMakeRect,
    NSPanel,
    NSScreen,
    NSStatusWindowLevel,
    NSString,
    NSView,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSWindowCollectionBehaviorStationary,
    NSWindowStyleMaskBorderless,
    NSWindowStyleMaskNonactivatingPanel,
)

W, H = 150, 32
BARS = 18  # bars end at x≈98, clear of the timer at x=110


class PillView(NSView):
    def initWithFrame_(self, frame):
        self = objc.super(PillView, self).initWithFrame_(frame)
        if self is None:
            return None
        self.levels = [0.0] * BARS
        self.label = "0:00"
        self.mode = "rec"
        return self

    def drawRect_(self, rect):
        bg = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(self.bounds(), H / 2, H / 2)
        NSColor.colorWithCalibratedWhite_alpha_(0.08, 0.9).setFill()
        bg.fill()
        dot = (NSColor.systemRedColor() if self.mode == "rec" else NSColor.systemYellowColor())
        dot.setFill()
        NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(12, H / 2 - 4, 8, 8)).fill()
        NSColor.colorWithCalibratedWhite_alpha_(1.0, 0.9).setFill()
        for i, lv in enumerate(self.levels):
            h = 3 + min(1.0, lv * 14) * (H - 14)
            NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(28 + i * 4, (H - h) / 2, 2.5, h), 1.2, 1.2).fill()
        attrs = {NSFontAttributeName: NSFont.monospacedDigitSystemFontOfSize_weight_(12, 0.3),
                 NSForegroundColorAttributeName: NSColor.whiteColor()}
        NSString.stringWithString_(self.label).drawAtPoint_withAttributes_((W - 40, H / 2 - 8), attrs)


def _screen_for(x, y):
    for s in NSScreen.screens():
        f = s.frame()
        if f.origin.x <= x <= f.origin.x + f.size.width and f.origin.y <= y <= f.origin.y + f.size.height:
            return s
    return NSScreen.mainScreen()


class Pill:
    def __init__(self):
        style = NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel
        p = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, W, H), style, NSBackingStoreBuffered, False)
        p.setLevel_(NSStatusWindowLevel)
        p.setOpaque_(False)
        p.setBackgroundColor_(NSColor.clearColor())
        p.setHasShadow_(True)
        p.setIgnoresMouseEvents_(True)
        p.setHidesOnDeactivate_(False)
        p.setCollectionBehavior_(NSWindowCollectionBehaviorCanJoinAllSpaces
                                 | NSWindowCollectionBehaviorFullScreenAuxiliary
                                 | NSWindowCollectionBehaviorStationary)
        self.view = PillView.alloc().initWithFrame_(NSMakeRect(0, 0, W, H))
        p.setContentView_(self.view)
        self.panel, self.visible = p, False

    def show(self, caret=None):
        """caret: (x, y, w, h) in AX coordinates (top-left origin), or None to use the mouse."""
        if caret:
            primary_h = NSScreen.screens()[0].frame().size.height
            x, y = caret[0] - W / 2, primary_h - (caret[1] + caret[3]) - H - 8
        else:
            m = NSEvent.mouseLocation()
            x, y = m.x - W / 2, m.y - H - 28
        vf = _screen_for(x + W / 2, y + H).visibleFrame()
        x = min(max(x, vf.origin.x + 8), vf.origin.x + vf.size.width - W - 8)
        y = min(max(y, vf.origin.y + 8), vf.origin.y + vf.size.height - H - 8)
        self.view.levels = [0.0] * BARS
        self.panel.setFrameOrigin_((x, y))
        self.panel.orderFrontRegardless()
        self.visible = True

    def update(self, level, seconds, mode="rec"):
        v = self.view
        v.mode = mode
        if mode == "rec":
            v.levels = v.levels[1:] + [level]
        v.label = f"{int(seconds) // 60}:{int(seconds) % 60:02d}" if mode == "rec" else "…"
        v.setNeedsDisplay_(True)

    def hide(self):
        if self.visible:
            self.panel.orderOut_(None)
            self.visible = False
