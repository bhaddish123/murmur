"""Settings window (guide Phase 4): hotkey, model, polish, history retention and the other switches.

Built from a list of row specs so the window and config.json can't drift apart. Every change is
reported through `on_change(key, value)`; the app saves it and applies it. Main thread only.
"""
import objc
from AppKit import (
    NSApp,
    NSBackingStoreBuffered,
    NSButton,
    NSButtonTypeSwitch,
    NSColor,
    NSFont,
    NSMakeRect,
    NSObject,
    NSPopUpButton,
    NSTextField,
    NSWindow,
    NSWindowStyleMaskClosable,
    NSWindowStyleMaskTitled,
)

W = 560
LABEL_W, CONTROL_X, CONTROL_W = 168, 188, 340
ROW_H, NOTE_H, PAD = 30, 17, 20


class _Target(NSObject):
    """Turns an AppKit control's target/action into a Python callback."""

    def initWithCallback_(self, cb):
        self = objc.super(_Target, self).init()
        if self is None:
            return None
        self.cb = cb
        return self

    def fire_(self, sender):
        self.cb(sender)


def _label(text, frame, small=False, align_right=False):
    f = NSTextField.labelWithString_(text)
    f.setFrame_(frame)
    if small:
        f.setFont_(NSFont.systemFontOfSize_(11))
        f.setTextColor_(NSColor.secondaryLabelColor())
    if align_right:
        f.setAlignment_(2)  # NSTextAlignmentRight
    return f


class SettingsWindow:
    def __init__(self, rows, on_change):
        """rows: [{"key", "label", "kind": "choice"|"toggle", "choices": {value: label}?, "note"?}]"""
        self.rows, self.on_change = rows, on_change
        self.controls, self.targets = {}, []
        height = PAD * 2 + sum(ROW_H + (NOTE_H if r.get("note") else 0) for r in rows)
        self.window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, W, height), NSWindowStyleMaskTitled | NSWindowStyleMaskClosable,
            NSBackingStoreBuffered, False)
        self.window.setTitle_("Murmur Settings")
        self.window.setReleasedWhenClosed_(False)  # closing only hides it
        view = self.window.contentView()
        y = height - PAD
        for r in rows:
            y -= ROW_H
            target = _Target.alloc().initWithCallback_(lambda sender, r=r: self._changed(r, sender))
            self.targets.append(target)
            if r["kind"] == "choice":
                view.addSubview_(_label(r["label"], NSMakeRect(PAD, y + 6, LABEL_W - PAD, 18), align_right=True))
                pop = NSPopUpButton.alloc().initWithFrame_pullsDown_(NSMakeRect(CONTROL_X, y + 2, CONTROL_W, 26), False)
                pop.addItemsWithTitles_(list(r["choices"].values()))
                pop.setTarget_(target)
                pop.setAction_("fire:")
                view.addSubview_(pop)
                self.controls[r["key"]] = pop
            else:
                box = NSButton.alloc().initWithFrame_(NSMakeRect(CONTROL_X, y + 4, CONTROL_W, 22))
                box.setButtonType_(NSButtonTypeSwitch)
                box.setTitle_(r["label"])
                box.setTarget_(target)
                box.setAction_("fire:")
                view.addSubview_(box)
                self.controls[r["key"]] = box
            if r.get("note"):
                y -= NOTE_H
                view.addSubview_(_label(r["note"], NSMakeRect(CONTROL_X + (0 if r["kind"] == "choice" else 20),
                                                              y + 4, CONTROL_W, 15), small=True))

    def _changed(self, row, sender):
        if row["kind"] == "choice":
            value = list(row["choices"].keys())[sender.indexOfSelectedItem()]
        else:
            value = bool(sender.state())
        self.on_change(row["key"], value)

    def sync(self, config, defaults):
        """Show the current settings (they can also change from the menu bar or config.json)."""
        for r in self.rows:
            c, value = self.controls[r["key"]], config.get(r["key"], defaults.get(r["key"]))
            if r["kind"] == "choice":
                keys = list(r["choices"].keys())
                if value in keys:
                    c.selectItemAtIndex_(keys.index(value))
            else:
                c.setState_(1 if value else 0)

    def show(self, config, defaults):
        self.sync(config, defaults)
        self.window.center()
        NSApp.activateIgnoringOtherApps_(True)  # Murmur has no Dock icon, so bring the window forward
        self.window.makeKeyAndOrderFront_(None)
