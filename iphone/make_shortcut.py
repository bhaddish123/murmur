"""Builds Murmur.shortcut (unsigned): Dictate Text → regex clean-up → dictionary → copy → notify."""
import json
import plistlib
import re
import sys
import uuid

out = sys.argv[1]
replace = json.load(open(__import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "..", "dictionary.json"))).get("replace", {})


def ref(uid, name):
    """The previous action's output, passed explicitly as this action's input."""
    return {"Value": {"OutputUUID": uid, "Type": "ActionOutput", "OutputName": name},
            "WFSerializationType": "WFTextTokenAttachment"}


actions, prev, prev_name = [], None, None


def add(identifier, params, output_name=None):
    global prev, prev_name
    uid = str(uuid.uuid4()).upper()
    p = dict(params, UUID=uid)
    if prev and identifier != "is.workflow.actions.dictatetext":
        p["WFInput"] = ref(prev, prev_name)
    actions.append({"WFWorkflowActionIdentifier": identifier, "WFWorkflowActionParameters": p})
    if output_name:
        prev, prev_name = uid, output_name


def regex(find, repl):
    add("is.workflow.actions.text.replace",
        {"WFReplaceTextFind": find, "WFReplaceTextReplace": repl,
         "WFReplaceTextRegularExpression": True, "WFReplaceTextCaseSensitive": False},
        "Updated Text")


add("is.workflow.actions.dictatetext",
    {"WFSpeechLanguage": "en-US", "WFDictateTextStopListening": "After Pause"}, "Dictated Text")
regex(r"[^.!?]*[.!?]?\s*(actually,?\s*)?scratch that[,.!]?\s*", "")               # scratch that
regex(r"\b(mm+-hmm+|uh+-huh|um+|uh+|erm+|ah+|hmm+)\b[,.]?\s*", "")               # fillers
regex(r"\b(?!(?:that|had|very|so|no|bye|yeah|really)\b)(\w+)(\s+\1\b)+", "$1")   # "the the" stutters
regex(r"[,.]?\s*\bnew paragraph\b[,.]?\s*", "\n\n")
regex(r"[,.]?\s*\bnew line\b[,.]?\s*", "\n")
regex(r"[,.]?\s*\bbullet point\b[,.:]?\s*", "\n- ")
for heard, written in sorted(replace.items(), key=lambda kv: -len(kv[0])):        # your dictionary
    regex(r"\b" + re.escape(heard).replace("\\ ", " ") + r"\b", written)
final_text = prev  # the cleaned text: copied, then shown in the notification so you can see what was copied
add("is.workflow.actions.setclipboard", {})
add("is.workflow.actions.notification", {"WFNotificationActionTitle": "Murmur copied",
    "WFNotificationActionBody": {"Value": {"string": "\ufffc", "attachmentsByRange": {
        "{0, 1}": {"OutputUUID": final_text, "Type": "ActionOutput", "OutputName": "Updated Text"}}},
        "WFSerializationType": "WFTextTokenString"}})

plistlib.dump({
    "WFWorkflowName": "Murmur",
    "WFWorkflowActions": actions,
    "WFWorkflowClientVersion": "2605.0.5",
    "WFWorkflowMinimumClientVersion": 900,
    "WFWorkflowMinimumClientVersionString": "900",
    "WFWorkflowIcon": {"WFWorkflowIconStartColor": 4282601983, "WFWorkflowIconGlyphNumber": 59511},
    "WFWorkflowImportQuestions": [],
    "WFWorkflowInputContentItemClasses": [],
    "WFWorkflowOutputContentItemClasses": [],
    "WFWorkflowTypes": [],
    "WFQuickActionSurfaces": [],
    "WFWorkflowHasShortcutInputVariables": False,
}, open(out, "wb"), fmt=plistlib.FMT_BINARY)
print(f"{len(actions)} actions → {out}")
