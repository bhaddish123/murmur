"""Daily report flags (the nightly review's input)."""
import datetime

import pytest

pytest.importorskip("app")
from daily_report import build_report, flags_for  # noqa: E402


def e(text, raw=None, **kw):
    return {"time": "2026-11-14T18:00:00", "app": "Code", "text": text, "raw": raw or text, **kw}


@pytest.mark.parametrize("entry, expect", [
    (e("You can see how that prompt went. It is. Inaccurate again."), "fragment"),
    (e("but like basically what I'm saying"), "filler 'like'"),
    (e("it's not it's not as accurate"), "repeated"),
    (e("I measured the audited the code"), "self-correction"),
    (e("worked with Barekit on it"), "capitalized mid-sentence"),
    (e("ok", e2e_ms=1500), "slow"),
])
def test_flags_real_problems(entry, expect):
    assert any(expect in f for f in flags_for(entry))


@pytest.mark.parametrize("entry", [
    e(" What am I doing today?"),                 # leading space from cursor context
    e("You're pretty good. So today we go kayaking."),
    e("I like it a lot."),
    e("Thanks. See you at five.", e2e_ms=400),
    e("Send it to Bereket.", ),
])
def test_clean_dictations_not_flagged(entry):
    assert flags_for(entry, known_words=["Bereket"]) == []


def test_report_lists_every_dictation_and_counts_flags():
    r = build_report([e("Fine."), e("It is. Inaccurate again.")], [], datetime.datetime(2026, 11, 14))
    assert "2 dictations · 1 flagged" in r and r.count("## ") == 2
