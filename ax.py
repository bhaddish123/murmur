"""Accessibility (AX) helpers: read the focused text field, detect that a paste landed, insert text.

Every call is best-effort: apps that don't expose AX text (many Electron/web views, terminals)
just return None, and the caller falls back to plain clipboard paste with a fixed wait.
Messaging timeout is short so a hung app can't stall dictation.
"""
from ApplicationServices import (
    AXUIElementCopyAttributeValue,
    AXUIElementGetPid,
    AXUIElementCopyParameterizedAttributeValue,
    AXUIElementCreateSystemWide,
    AXUIElementSetAttributeValue,
    AXUIElementSetMessagingTimeout,
    AXValueCreate,
    AXValueGetValue,
    kAXErrorSuccess,
    kAXValueCFRangeType,
    kAXValueCGRectType,
)

TIMEOUT_S = 0.15
CONTEXT_CHARS = 300


def _get(el, attr):
    err, value = AXUIElementCopyAttributeValue(el, attr, None)
    return value if err == kAXErrorSuccess else None


def focused_element():
    try:
        system = AXUIElementCreateSystemWide()
        AXUIElementSetMessagingTimeout(system, TIMEOUT_S)
        el = _get(system, "AXFocusedUIElement")
        if el is not None:
            AXUIElementSetMessagingTimeout(el, TIMEOUT_S)
        return el
    except Exception:
        return None


def focused_app_name():
    """Name of the app that has keyboard focus, asked live via AX (never stale), or None."""
    try:
        from AppKit import NSRunningApplication
        system = AXUIElementCreateSystemWide()
        AXUIElementSetMessagingTimeout(system, TIMEOUT_S)
        app = _get(system, "AXFocusedApplication")
        if app is None:
            return None
        err, pid = AXUIElementGetPid(app, None)
        if err != kAXErrorSuccess:
            return None
        running = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        return str(running.localizedName()) if running is not None else None
    except Exception:
        return None


def char_count(el):
    if el is None:
        return None
    try:
        n = _get(el, "AXNumberOfCharacters")
        return int(n) if n is not None else None
    except Exception:
        return None


def range_from_axvalue(v):
    """(location, length) from an AXValue CFRange. PyObjC returns it as a plain tuple."""
    ok, rng = AXValueGetValue(v, kAXValueCFRangeType, None)
    if not ok:
        return None
    if hasattr(rng, "location"):
        return int(rng.location), int(rng.length)
    return int(rng[0]), int(rng[1])


def selected_range(el):
    try:
        v = _get(el, "AXSelectedTextRange") if el is not None else None
        return range_from_axvalue(v) if v is not None else None
    except Exception:
        return None


def string_for_range(el, loc, length):
    rng = AXValueCreate(kAXValueCFRangeType, (loc, length))
    err, s = AXUIElementCopyParameterizedAttributeValue(el, "AXStringForRange", rng, None)
    return str(s) if err == kAXErrorSuccess and s is not None else None


def context(el):
    """(text before cursor, text after cursor), up to CONTEXT_CHARS each, or (None, None)."""
    try:
        sel, total = selected_range(el), char_count(el)
        if sel is None or total is None:
            return None, None
        loc, length = sel
        start = max(0, loc - CONTEXT_CHARS)
        before = string_for_range(el, start, loc - start) if loc > 0 else ""
        end = loc + length
        after = string_for_range(el, end, min(CONTEXT_CHARS, total - end)) if total > end else ""
        return before, after
    except Exception:
        return None, None


def caret_rect(el):
    """Screen rect (x, y, w, h) of the caret, top-left origin, or None."""
    try:
        sel = selected_range(el)
        if sel is None:
            return None
        rng = AXValueCreate(kAXValueCFRangeType, (sel[0], 0))
        err, v = AXUIElementCopyParameterizedAttributeValue(el, "AXBoundsForRange", rng, None)
        if err != kAXErrorSuccess or v is None:
            return None
        ok, r = AXValueGetValue(v, kAXValueCGRectType, None)
        if not ok or (r.size.width == 0 and r.size.height == 0 and r.origin.x == 0):
            return None
        return r.origin.x, r.origin.y, r.size.width, r.size.height
    except Exception:
        return None


def insert_text(el, text):
    """Replace the selection with `text` via AX. True only if the field's length visibly changed."""
    if el is None:
        return False
    try:
        before = char_count(el)
        if before is None:
            return False
        err = AXUIElementSetAttributeValue(el, "AXSelectedText", text)
        # some apps report success without inserting, so trust only a visible length change
        return err == kAXErrorSuccess and char_count(el) != before
    except Exception:
        return False
