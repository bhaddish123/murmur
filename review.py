"""The guide's manual checks, made easy: list your last dictations and write a checklist to fill in.

    .venv/bin/python review.py              # last 20 dictations
    .venv/bin/python review.py --last 40

Writes checks/check-<date>-<time>.md: one row per dictation (app, time, latency, what was typed)
with an empty "Fixes needed" column. Fill it in, then count:
  - Phase 2 check: the first word is never clipped (20 tries in Notes)
  - Phase 3 check: 20 dictations in Slack, Gmail (Chrome), VS Code, Notes, Messages need ≤ 1 fix in total
"""
import argparse
import datetime
import json
import statistics

from app import DATA, HISTORY_PATH


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--last", type=int, default=20)
    n = ap.parse_args().last
    if not HISTORY_PATH.exists():
        print("No history yet: dictate first (and check Settings → Keep history isn't Off).")
        return
    entries = [json.loads(ln) for ln in HISTORY_PATH.read_text().splitlines() if ln.strip()][-n:]
    if not entries:
        print("History is empty.")
        return
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    out = DATA / "checks" / f"check-{stamp}.md"
    out.parent.mkdir(exist_ok=True)
    lat = [e["e2e_ms"] for e in entries if e.get("e2e_ms") is not None]
    apps = sorted({e.get("app") or "?" for e in entries})
    lines = [f"# Murmur check, {stamp}", "",
             f"{len(entries)} dictations · apps: {', '.join(apps)}"
             + (f" · key release → text: median {statistics.median(lat):.0f} ms, max {max(lat)} ms" if lat else ""),
             "", "Fill in **Fixes needed** (0 if the text was right as typed). Phase 3 passes at ≤ 1 in total.", "",
             "| # | App | Time | ms | Typed | Fixes needed |", "|---|---|---|---|---|---|"]
    for i, e in enumerate(entries, 1):
        text = e["text"].replace("\n", " ⏎ ").replace("|", "\\|").strip()
        lines.append(f"| {i} | {e.get('app') or '?'} | {e['time'][11:16]} | {e.get('e2e_ms', '')} | {text} |  |")
    lines += ["", "**Total fixes:** ", "", "First word clipped in any try (Phase 2)? yes / no", ""]
    out.write_text("\n".join(lines))
    for i, e in enumerate(entries, 1):
        print(f"{i:>2}. [{e.get('app') or '?'}] {e.get('e2e_ms', '?')} ms  {e['text'][:90]!r}")
    print(f"\nChecklist written to {out}")


if __name__ == "__main__":
    main()
