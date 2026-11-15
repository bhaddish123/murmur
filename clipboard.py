"""Clipboard via NSPasteboard: snapshot and restore *every* item and type (images, files, rich text).

`write_text` marks Murmur's temporary text as transient/concealed (nspasteboard.org convention)
so clipboard managers don't record it, and returns the pasteboard's changeCount so the
caller can tell whether anyone else wrote to the clipboard before restoring.
"""
from AppKit import NSPasteboard, NSPasteboardItem, NSPasteboardTypeString

TRANSIENT = "org.nspasteboard.TransientType"
CONCEALED = "org.nspasteboard.ConcealedType"


def _pb():
    return NSPasteboard.generalPasteboard()


def change_count():
    return _pb().changeCount()


def snapshot():
    """List of {type: NSData} per item. Copies data now, since the owner app may quit later."""
    items = []
    for item in _pb().pasteboardItems() or []:
        types = {}
        for t in item.types():
            data = item.dataForType_(t)
            if data is not None:
                types[str(t)] = data
        if types:
            items.append(types)
    return items


def restore(items):
    pb = _pb()
    pb.clearContents()
    objs = []
    for types in items:
        it = NSPasteboardItem.alloc().init()
        for t, data in types.items():
            it.setData_forType_(data, t)
        objs.append(it)
    if objs:
        pb.writeObjects_(objs)


def write_text(text, transient=True):
    pb = _pb()
    pb.clearContents()
    item = NSPasteboardItem.alloc().init()
    item.setString_forType_(text, NSPasteboardTypeString)
    if transient:
        item.setString_forType_("", TRANSIENT)
        item.setString_forType_("", CONCEALED)
    pb.writeObjects_([item])
    return pb.changeCount()


def read_text():
    return _pb().stringForType_(NSPasteboardTypeString)
