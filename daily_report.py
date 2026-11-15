"""Daily review report: the last 24 h of dictations, with likely problems flagged.

    .venv/bin/python daily_report.py            # last 24 hours → reports/YYYY-MM-DD.md
    .venv/bin/python daily_report.py --hours 72

The nightly job (macos/nightly.sh) gives this report to Claude Code to fix what rules can fix.
Flags are heuristics: a flagged line is a candidate, not proof of a bug.
"""
import argparse
import datetime
import json
import re
from pathlib import Path

from app import DATA, DICT_PATH, HISTORY_PATH, load_json

SLOW_MS = 1000


def flags_for(entry: dict, known_words=()) -> list[str]:
    """Pure: the problems this one dictation probably has."""
    text, raw = entry.get("text", "").strip(), entry.get("raw", "")
    out = []
    # a 1-2 word "sentence" mid-text usually means a pause was punctuated ("It is. Inaccurate again.")
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]
    if len(sentences) > 1:
        frags = [s for s in sentences[1:] if len(s.split()) <= 2 and not re.fullmatch(r"(?i)(yes|no|ok|okay|thanks|thank you|sure|right)[.!?]?", s)]
        if frags:
            out.append(f"fragment sentence(s): {frags}")
    if re.search(r"\b([\w']+(?:\s+[\w']+){0,3})\s+\1\b", text, re.I):
        out.append("repeated word/phrase left in")
    if re.search(r"\b(?:but|and|so|just|to|I'm|is|was)\s+like\s+(?!it\b|that\b|this\b|a\b|the\b)", text, re.I) or ", like," in text:
        out.append("filler 'like'")
    if re.search(r"(?i)\b(?:\w+)\s+(?:the|a)\s+\w+ed\s+the\b", text):
        out.append("possible self-correction")
    known = {w.lower() for w in known_words}
    mid_caps = [w for w in re.findall(r"(?<![.!?]\s)(?<!^)\b([A-Z][a-z]{2,})\b", text)
                if w.lower() not in known and w not in {"I", "I'm"}]
    if mid_caps:
        out.append(f"capitalized mid-sentence (name or mishearing?): {sorted(set(mid_caps))}")
    if text and text[:1].islower() and not entry.get("context"):
        out.append("starts lowercase")
    if raw and len(raw.split()) >= 4 and len(text.split()) < 0.6 * len(raw.split()):
        out.append("cleanup removed a lot of words")
    if (entry.get("e2e_ms") or 0) > SLOW_MS:
        out.append(f"slow: {entry['e2e_ms']} ms after release")
    if entry.get("insert") == "ax":
        out.append("paste didn't land; inserted via Accessibility")
    return out


def build_report(entries, known_words, now) -> str:
    flagged = [(e, flags_for(e, known_words)) for e in entries]
    n_flag = sum(1 for _, f in flagged if f)
    lat = sorted(e["e2e_ms"] for e in entries if e.get("e2e_ms") is not None)
    lines = [f"# Murmur daily report, {now:%Y-%m-%d}", "",
             f"{len(entries)} dictations · {n_flag} flagged"
             + (f" · median {lat[len(lat) // 2]} ms after release" if lat else ""), ""]
    for i, (e, f) in enumerate(flagged, 1):
        lines += [f"## {i}. {e.get('app') or '?'} · {e['time'][11:16]} · {e.get('e2e_ms', '?')} ms"
                  + (" · FLAGGED" if f else ""),
                  f"- raw:  {e.get('raw', '')!r}", f"- text: {e.get('text', '')!r}"]
        lines += [f"- flag: {x}" for x in f]
        lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=24)
    ap.add_argument("--since", help="ISO time; skip dictations older than this (e.g. the last code change)")
    args = ap.parse_args()
    now = datetime.datetime.now()
    since = now - datetime.timedelta(hours=args.hours)
    if args.since:
        changed = datetime.datetime.fromisoformat(args.since).astimezone().replace(tzinfo=None)
        since = max(since, changed)
    entries = []
    if HISTORY_PATH.exists():
        for ln in HISTORY_PATH.read_text().splitlines():
            try:
                e = json.loads(ln)
                if datetime.datetime.fromisoformat(e["time"]) >= since:
                    entries.append(e)
            except Exception:
                continue
    out_dir = DATA / "reports"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{now:%Y-%m-%d}.md"
    out.write_text(build_report(entries, load_json(DICT_PATH, {}).get("words", []), now) + "\n")
    print(out if entries else "")  # empty line = nothing dictated, nightly job stops


if __name__ == "__main__":
    main()
