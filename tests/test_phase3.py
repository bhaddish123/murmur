"""Phase 3: spoken commands, cursor context, polish guard, insert strategy, clipboard round-trip."""
from unittest import mock

import pytest

from cleanup import accept_polish, apply_context, clean_text, polish_messages, tone_for_app


# ---- spoken commands -------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("period", "."), ("Period.", "."), ("comma", ","), ("Question mark?", "?"),
    ("exclamation point", "!"), ("full stop", "."),
])
def test_standalone_punctuation(raw, expected):
    assert clean_text(raw) == expected


@pytest.mark.parametrize("raw", ["the period of time", "add a comma here", "that's a question mark for me"])
def test_punctuation_words_inside_sentences_are_left_alone(raw):
    assert clean_text(raw) == raw[0].upper() + raw[1:]


@pytest.mark.parametrize("raw, expected", [
    ("groceries bullet point milk bullet point eggs", "Groceries\n- Milk\n- Eggs"),
    ("Bullet point, milk. Bullet point, eggs.", "- Milk\n- Eggs"),
    ("bullet point ship the AppSec fix, then tell Andrew. bullet point lunch",
     "- Ship the AppSec fix, then tell Andrew\n- Lunch"),
])
def test_bullet_points(raw, expected):
    assert clean_text(raw, {"app sec": "AppSec"}) == expected


@pytest.mark.parametrize("raw, expected", [
    ("this is all caps urgent ok", "This is URGENT ok"),
    ("All caps, asap. please reply", "ASAP. Please reply"),
])
def test_all_caps(raw, expected):
    assert clean_text(raw) == expected


# ---- Phase 1 audit findings, now fixed -----------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("I know that that is true", "I know that that is true"),
    ("she had had enough", "She had had enough"),
    ("push the the fix", "Push the fix"),          # real stutter still collapsed
    ("use a list, e.g. apples", "Use a list, e.g. apples"),
    ("we need it by 5 p.m. tomorrow", "We need it by 5 p.m. tomorrow"),
    ("Done. now what", "Done. Now what"),           # a real sentence end still capitalizes
])
def test_audit_fixes(raw, expected):
    assert clean_text(raw) == expected


# ---- cursor context ------------------------------------------------------------

def test_no_context_unchanged():
    assert apply_context("Hello there.", None) == "Hello there."


def test_mid_sentence_lowercases_adds_space_drops_period():
    assert apply_context("And eggs.", "I need milk,", " for the cake") == " and eggs"


def test_mid_sentence_keeps_period_at_end_of_field():
    assert apply_context("Eggs.", "I need milk and", "") == " eggs."


@pytest.mark.parametrize("before", ["Testing, testing", "hey are you free", "Quick test", "Notes"])
def test_text_without_period_before_cursor_keeps_capital(before):
    """Regression: these all lost their capital (chat messages / earlier dictations rarely end in '.')."""
    assert apply_context("What are we eating today?", before) == " What are we eating today?"


@pytest.mark.parametrize("before", ["I went to the", "We talked about", "milk, eggs;", "It was really"])
def test_clear_continuation_lowercases(before):
    assert apply_context("The store.", before).startswith(" the store")


@pytest.mark.parametrize("first", ["I", "I'm", "AppSec", "GitHub", "Bereket"])
def test_mid_sentence_keeps_capitals_that_matter(first):
    out = apply_context(f"{first} went home.", "And then", None, keep_words=["Bereket"])
    assert out == f" {first} went home."


def test_after_sentence_end_keeps_capital_and_adds_space():
    assert apply_context("New idea.", "Done.", None) == " New idea."


def test_after_space_or_newline_no_extra_space():
    assert apply_context("Hello.", "Done. ", None) == "Hello."
    assert apply_context("Hello.", "Done.\n", None) == "Hello."


def test_start_of_field():
    assert apply_context("Hello.", "", "") == "Hello."


def test_standalone_punctuation_attaches():
    assert apply_context(".", "the end", "") == "."


def test_continues_bulleted_list():
    assert apply_context("Second\nThird", "- First\n- ") == "Second\n- Third"


def test_continues_numbered_list():
    assert apply_context("Second\nThird", "1. First\n2. ") == "Second\n3. Third"


# ---- polish prompt + guard ---------------------------------------------------------

@pytest.mark.parametrize("app_name, tone", [
    ("Slack", "casual"), ("Messages", "casual"), ("WhatsApp", "casual"), ("Discord", "casual"),
    ("Code", "exact"), ("Cursor", "exact"), ("Terminal", "exact"), ("Xcode", "exact"),
    ("Mail", "professional"), ("Google Chrome", "professional"), (None, "professional"),
])
def test_tone_for_app(app_name, tone):
    assert tone_for_app(app_name) == tone


def test_exact_apps_are_never_polished():
    assert polish_messages("git push origin main", "Terminal") is None


def test_polish_prompt_contains_text_and_tone():
    msgs = polish_messages("so i think we ship it", "Slack")
    assert msgs[-1]["content"] == "so i think we ship it" and "Casual" in msgs[0]["content"]


@pytest.mark.parametrize("out, ok", [
    ("So I think we should ship it today.", True),
    ('"So I think we should ship it today."', True),         # quotes stripped
    ("Fixed text: So I think we should ship it today.", True),
    ("", False), (None, False),
    ("Sure! Here is a cleaned-up version of your text, with grammar fixed: so I think we should "
     "ship it today, and also here are some other thoughts about shipping.", False),  # rambling
    ("We deploy tomorrow.", False),                           # rewrote the meaning
])
def test_accept_polish(out, ok):
    original = "so i think we should ship it today"
    got = accept_polish(original, out)
    assert (got is not None) == ok
    if ok:
        assert got == "So I think we should ship it today."


# ---- insert strategy (fake AX + clipboard) -------------------------------------------

app = pytest.importorskip("app")


class FakeField:
    def __init__(self, lands=True, len_=10):
        self.len, self.lands, self.inserted = len_, lands, []


@pytest.fixture
def fake_env(monkeypatch):
    clip = {"items": [{"public.png": b"img"}], "count": 1}

    def write_text(text, transient=True):
        clip["items"], clip["count"] = [{"public.utf8-plain-text": text}], clip["count"] + 1
        return clip["count"]

    def restore(items):
        clip["items"], clip["count"] = items, clip["count"] + 1

    monkeypatch.setattr(app.clipboard, "snapshot", lambda: list(clip["items"]))
    monkeypatch.setattr(app.clipboard, "write_text", write_text)
    monkeypatch.setattr(app.clipboard, "restore", restore)
    monkeypatch.setattr(app.clipboard, "change_count", lambda: clip["count"])
    monkeypatch.setattr(app.ax, "char_count", lambda f: f.len if f else None)
    monkeypatch.setattr(app.ax, "selected_range", lambda f: (f.len, 0) if f else None)

    def ax_insert(f, text):
        f.inserted.append(text); f.len += len(text)
        return True
    monkeypatch.setattr(app.ax, "insert_text", ax_insert)
    monkeypatch.setattr(app.time, "sleep", lambda *_: None)

    m = app.Murmur.__new__(app.Murmur)
    m.config = {"restore_clipboard": True}
    m.kb = mock.MagicMock()

    def on_cmd_v(field):
        # the ⌘V keystroke: a field that accepts paste grows immediately
        def release(key):
            if key == "v" and field is not None and field.lands:
                field.len += 5
        m.kb.release.side_effect = release
    return m, clip, on_cmd_v


def test_paste_lands_and_clipboard_restored(fake_env):
    m, clip, on_cmd_v = fake_env
    field = FakeField(lands=True)
    on_cmd_v(field)
    *_, method = m.insert("hello", field, "Notes")
    assert method == "paste" and field.inserted == []
    assert clip["items"] == [{"public.png": b"img"}]


def test_paste_fails_falls_back_to_ax(fake_env):
    m, clip, on_cmd_v = fake_env
    field = FakeField(lands=False)
    on_cmd_v(field)
    *_, method = m.insert("hello", field, "Notes")
    assert method == "ax" and field.inserted == ["hello"]
    assert clip["items"] == [{"public.png": b"img"}]


def test_no_ax_fallback_in_browsers(fake_env):
    """A slow paste in Chrome must never also be inserted via AX (it would appear twice)."""
    m, clip, on_cmd_v = fake_env
    field = FakeField(lands=False)
    on_cmd_v(field)
    *_, method = m.insert("hello", field, "Google Chrome")
    assert method == "paste-unconfirmed" and field.inserted == []


def test_unwatchable_field_uses_fixed_wait(fake_env):
    m, clip, on_cmd_v = fake_env
    on_cmd_v(None)
    *_, method = m.insert("hello", None, "Slack")
    assert method == "paste" and clip["items"] == [{"public.png": b"img"}]


def test_clipboard_not_restored_if_user_copied_meanwhile(fake_env, monkeypatch):
    m, clip, on_cmd_v = fake_env
    on_cmd_v(None)
    real_sleep_calls = []

    def user_copies(*_):
        real_sleep_calls.append(1)
        clip["items"], clip["count"] = [{"public.utf8-plain-text": "user copy"}], clip["count"] + 1
    monkeypatch.setattr(app.time, "sleep", user_copies)
    m.insert("hello", None, "Slack")
    assert clip["items"] == [{"public.utf8-plain-text": "user copy"}]


# ---- regression: real AXValue parsing (crashed every paste in native apps) -------------

def test_range_from_real_axvalue():
    ax = pytest.importorskip("ax")
    from ApplicationServices import AXValueCreate, kAXValueCFRangeType
    assert ax.range_from_axvalue(AXValueCreate(kAXValueCFRangeType, (12, 3))) == (12, 3)


def test_ax_errors_never_block_paste(fake_env, monkeypatch):
    """If AX misbehaves, the paste must still happen."""
    m, clip, on_cmd_v = fake_env
    on_cmd_v(None)
    boom = mock.Mock(side_effect=AttributeError("'tuple' object has no attribute 'location'"))
    monkeypatch.setattr(app.ax, "selected_range", boom)
    monkeypatch.setattr(app.ax, "char_count", boom)
    *_, method = m.insert("hello", object(), "Notes")
    assert method == "paste" and m.kb.press.called


# ---- fixes from real dictations (2026-11-14) ------------------------------------------

from cleanup import join_chunks  # noqa: E402


def test_chunk_capitals_undone_mid_sentence():
    pieces = ["One thing though that I'm realizing is that the clock is colliding with",
              "The voice memo part, like they're too close together. Where can I manually",
              "Change this."]
    assert join_chunks(pieces) == ("One thing though that I'm realizing is that the clock is colliding with "
                                   "the voice memo part, like they're too close together. Where can I manually change this.")


def test_chunk_capitals_kept_after_sentence_end():
    assert join_chunks(["We shipped it.", "Then we left."]) == "We shipped it. Then we left."


@pytest.mark.parametrize("first", ["I", "I'm", "AppSec", "Bereket"])
def test_chunk_capitals_kept_for_names_and_I(first):
    assert join_chunks(["and then", f"{first} said yes"], keep_words=["Bereket"]) == f"and then {first} said yes"


def test_join_skips_empty_pieces():
    assert join_chunks(["", "Hello there", "  "]) == "Hello there"


def test_live_transcriber_uses_join_chunks():
    from stream import LiveTranscriber

    class Seq:
        def __init__(self):
            self.replies = iter(["We talked about", "The plan."])

        def transcribe(self, audio, words=None):
            return next(self.replies)

    lt = LiveTranscriber(Seq(), None, None)
    lt.pieces = ["We talked about"]
    lt.asr.replies = iter(["The plan."])
    lt.vad = type("V", (), {"speech_segments": lambda self, a: [(0, len(a))]})()
    import numpy as np
    assert lt.finish(np.ones(16000, np.float32)) == "We talked about the plan."


@pytest.mark.parametrize("raw, expected", [
    ("And you can see here with the sentence and how it's structured, it's not It's not as accurate as Wispr Flow.",
     "And you can see here with the sentence and how it's structured, it's not as accurate as Wispr Flow."),
    ("I think we should, I think we should ship it", "I think we should ship it"),
    ("send it to send it to Andrew", "Send it to Andrew"),
])
def test_restarted_phrases_collapsed(raw, expected):
    assert clean_text(raw) == expected


@pytest.mark.parametrize("raw", ["I know that that is true", "she had had enough", "Testing, testing, one two"])
def test_real_repeats_still_kept(raw):
    assert clean_text(raw) == raw[0].upper() + raw[1:]


def test_whisper_flow_dictionary_entry():
    import json
    from app import DICT_PATH
    d = json.loads(DICT_PATH.read_text())
    assert "Wispr" in d["words"]
    assert clean_text("it's not as accurate as Whisper Flow.", d["replace"]) == "It's not as accurate as Wispr Flow."


def test_pill_bars_clear_of_timer():
    pill = pytest.importorskip("pill")
    bars_end = 28 + (pill.BARS - 1) * 4 + 2.5
    assert bars_end + 6 <= pill.W - 40  # at least 6 px gap before the timer


# ---- question marks ------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("Where can I manually change this.", "Where can I manually change this?"),
    ("Where can I manually change this. Before I ask you to just automatically change this yourself.",
     "Where can I manually change this? Before I ask you to just automatically change this yourself."),
    ("can you send it to Andrew", "Can you send it to Andrew?"),
    ("Do you have a minute.", "Do you have a minute?"),
    ("Is it ready. Ship it.", "Is it ready? Ship it."),
    ("What's the plan.", "What's the plan?"),
    ("How do I fix this.", "How do I fix this?"),
    ("Who is coming to lunch.", "Who is coming to lunch?"),
    ("Does it work on Chrome.", "Does it work on Chrome?"),
    ("Have you seen the AppSec report.", "Have you seen the AppSec report?"),
    ("Where have they gone.", "Where have they gone?"),
    ("groceries bullet point is it fresh bullet point milk", "Groceries\n- Is it fresh?\n- Milk"),
])
def test_questions_get_question_marks(raw, expected):
    assert clean_text(raw) == expected


@pytest.mark.parametrize("raw", [
    "What I mean is we ship.", "How you do it matters.", "Do it now.", "Have a good day.",
    "Had a great time.", "Will is coming tomorrow.", "Can't wait to see it.", "I wonder where I can find it.",
    "Is this okay! Yes.", "We need it by 5 p.m. tomorrow.", "That is the question.",
])
def test_statements_are_not_turned_into_questions(raw):
    assert clean_text(raw) == raw


@pytest.mark.parametrize("raw, expected", [
    ("Okay, so I'm just like Mm-hmm. I'm trying to figure it out", "Okay, so I'm just like I'm trying to figure it out"),
    ("uh-huh that works", "That works"),
])
def test_mm_hmm_leaves_no_dash(raw, expected):
    assert clean_text(raw) == expected


# ---- chat apps: no final period -------------------------------------------------------

from cleanup import chat_style  # noqa: E402


@pytest.mark.parametrize("app_name", ["Messages", "WhatsApp", "Slack", "Discord", "Telegram", "Signal"])
def test_chat_apps_drop_final_period(app_name):
    assert chat_style("On my way. See you soon.", app_name) == "On my way. See you soon"


@pytest.mark.parametrize("text", ["Are you free?", "Let's go!", "Hmm, not sure...", "See you at 5 p.m.",
                                  "Bring chips, dip, etc.", "No period here"])
def test_chat_keeps_other_endings(text):
    assert chat_style(text, "Messages") == text


@pytest.mark.parametrize("app_name", ["Mail", "Notes", "Code", "Google Chrome", None])
def test_non_chat_apps_keep_period(app_name):
    assert chat_style("See you soon.", app_name) == "See you soon."


def test_chat_style_keeps_leading_context_space():
    assert chat_style(" and then we left.", "Slack") == " and then we left"


# ---- chunk joins at pauses (real dictation, 2026-11-14) -------------------------------

@pytest.mark.parametrize("pieces, expected", [
    (["Okay, now question. How in the upgrade markdown file am I supposed to test this?", "properly."],
     "Okay, now question. How in the upgrade markdown file am I supposed to test this properly?"),
    (["Are you coming?", "tonight. Then we eat."], "Are you coming tonight? Then we eat."),
    (["Ship it.", "then celebrate."], "Ship it then celebrate."),
    (["We shipped it.", "Then we left."], "We shipped it. Then we left."),   # real sentence start kept
    (["We meet at 5 p.m.", "tomorrow works."], "We meet at 5 p.m. tomorrow works."),  # abbreviation kept
])
def test_lowercase_chunk_continues_previous_sentence(pieces, expected):
    assert join_chunks(pieces) == expected


# ---- ellipsis kept (real dictation 2026-11-14 19:11) -----------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("I honestly don't feel like doing these steps, but... Um, if you think I have to",
     "I honestly don't feel like doing these steps, but... if you think I have to"),
    ("Well... I guess so.", "Well... I guess so."),
    ("hmm, not sure...", "Not sure..."),
    ("Done.. next", "Done. Next"),          # a doubled dot is still squashed
    ("Wait. Really?", "Wait. Really?"),
])
def test_ellipsis_survives_cleanup(raw, expected):
    assert clean_text(raw) == expected


def test_chunk_after_ellipsis_is_not_damaged():
    assert join_chunks(["but...", "if you think"]) == "but... if you think"


def test_restart_keeps_the_corrected_last_attempt():
    """Real dictation 2026-11-14 19:20: the speaker's second attempt is the one they meant."""
    assert clean_text("I should do that that daily um that Daily Report.") == "I should do that that Daily Report."
