You are running unattended as Murmur's nightly review. Nobody is watching; be conservative.

Murmur is a local dictation app in this folder. Read README.md and Section 8 of
MURMUR_UPGRADE_GUIDE.md first. Today's report of real dictations is at: {REPORT}

Each entry has `raw` (what the speech model heard) and `text` (what Murmur typed after cleanup),
plus heuristic flags. A flag is a hint, not proof.

## Your job

1. Read the whole report. For each problem, decide which kind it is:
   - **Dictionary:** a name or term consistently misheard or mis-capitalized → `dictionary.json`
     (`words` for recognition hints, `replace` for spelling). Only add a `replace` entry when the
     heard phrase can't plausibly mean something else in normal writing.
   - **Cleanup rule:** a general, repeatable pattern that `cleanup.py` handles wrongly (punctuation,
     capitalization, fillers, repeats). The fix must be general, not tailored to one sentence.
   - **Not fixable by rules:** mishearings, self-corrections/restarts, filler "like" that can't be
     told apart from real "like", slowness. Don't change code for these.
2. Make **at most 3 changes**, the clearest wins first. If unsure, don't change; list it instead.
3. Every `cleanup.py` change needs a regression test in `tests/test_nightly.py` built from the real
   sentence (raw → expected text), plus a test that a nearby normal sentence is NOT changed.
   To check how the current code handles a sentence, write the test first and run it: you can run
   pytest, but not arbitrary Python.
4. Run `.venv/bin/python -m pytest -q -p no:warnings -m "not clipboard"` and make sure every test
   passes. If you can't get them all green, undo your change to that file.

## Hard rules

- Edit ONLY `cleanup.py`, `dictionary.json` and files under `tests/`. Nothing else.
- `cleanup.py` stays pure: no I/O, no network, no new imports beyond the standard library.
- Never delete or weaken an existing test to make a change pass.
- No network access, no new dependencies, no git commands (the wrapper script handles git).

## Finish with a short summary (this is appended to the report)

Plain text, under 15 lines:
- CHANGED: each change in one line (file, what, which report entry #)
- NOT FIXED: problems that need a person or an AI rewrite, one line each with the entry #
- TESTS: the final pass/fail count
