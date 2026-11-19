"""Meetings source, pure checks: one-word speaker labels, headings that are not speakers, first-name sides, leading discourse markers, the digit rule, the funnel and the extractor seam. No database."""
from __future__ import annotations

import asyncio
import uuid

import pytest

from gtm.modules.faq import meeting_extract as ex
from gtm.modules.faq import meeting_parse as mp
from gtm.modules.faq.meeting_funnel import Funnel, shape_of

HEAD = "﻿Meeting notes\r\nSummary: a demo.\r\n\r\n00:00:03\r\n\r\n"
ANSWER = "Yes, there are connectors for the common document stores, and the setup is done together with your admin during onboarding, step by step."


def real(*lines: str) -> str:
    return HEAD + "\r\n".join(lines)


def test_one_word_labels_mixed_with_full_names_are_turns():
    turns = mp.turns_of(real("Rep Alpha: Thanks for joining everyone today.", "Guest: Great, glad to be here.", "continuing the guest turn.", "Rep Alpha: Shall we begin?", "Guest Beta: Yes please."))
    assert [t.speaker for t in turns] == ["Rep Alpha", "Guest", "Rep Alpha", "Guest Beta"]
    assert turns[1].text == "Great, glad to be here. continuing the guest turn."


@pytest.mark.parametrize("line", ["Note: remember the deck.", "Summary: the call went well.", "Action: send the notes.", "Next steps: a follow up.", "Questions: a few.", "Question: what next here", "https://example.com/deck", "Okay: fine then", "A: short", "Averyveryverylongsinglewordlabel: text here"])
def test_headings_and_schemes_are_not_speakers(line):
    turns = mp.turns_of(real("Rep Alpha: Hello there everyone.", line, "Rep Alpha: Goodbye."))
    assert [t.speaker for t in turns] == ["Rep Alpha"]  # the heading line stayed inside the rep's turn
    assert line in turns[0].text


def test_time_and_digit_only_text_after_a_label_is_not_a_speaker():
    turns = mp.turns_of(real("Rep Alpha: Hello.", "Guest: 12345", "Rep Alpha: Bye."))
    assert [t.speaker for t in turns] == ["Rep Alpha"]


def test_unknown_short_label_on_its_own_counts_as_a_speaker():
    assert [t.speaker for t in mp.turns_of(real("Priya: Hello team, nice to see you all."))] == ["Priya"]


def test_first_name_sides_unique_and_ambiguous():
    ours, theirs = {"rep alpha"}, {"guest beta", "chris dale"}
    assert mp.side_of("Rep", ours, theirs, True) == "ours"
    assert mp.side_of("Guest", ours, theirs, True) == "theirs"
    assert mp.side_of("Chris", {"chris roe"}, theirs, True) is None  # on both sides: unsure, dropped
    assert mp.side_of("Stranger", ours, theirs, False) is None


def test_ambiguous_first_name_speaker_is_dropped_end_to_end():
    turns = [mp.Turn("Chris", "Does the product support single sign on for the whole team?"), mp.Turn("Rep", ANSWER)]
    assert mp.pairs_of(turns, {"rep alpha", "chris roe"}, {"chris dale"}, True) == []


def test_one_word_labels_pair_a_question_with_an_answer():
    turns = mp.turns_of(real("Guest: Does the product connect to our existing document storage?", "Rep: " + ANSWER))
    pairs = mp.pairs_of(turns, {"rep alpha"}, {"guest beta"}, True)
    assert len(pairs) == 1 and pairs[0][0].startswith("Does the product")


@pytest.mark.parametrize("text", ["And so how does the setup work for the team?", "Okay so what does the onboarding look like for a new team?", "Now can the product connect to document storage at all?", "Well, how long do the two onboarding sessions usually last overall?"])
def test_leading_discourse_markers_are_skipped(text):
    assert mp.is_real_question(text)


@pytest.mark.parametrize("text", ["And so how?", "Okay so what about it?", "How long do the 2 sessions usually last in the onboarding?", "Right so you know what I mean here?"])
def test_short_after_marker_and_digits_still_rejected(text):
    assert not mp.is_real_question(text)


def test_funnel_shapes_hide_names_and_count_words():
    assert shape_of("Does it support Okta for sso please?") == "does it support ... (7w)"
    assert shape_of("Can Beacon Studio do this?") == "can <N> <N> ... (5w)"
    f = Funnel()
    for _ in range(5):
        f.reject("s", ["contains digit"], "Does it support 3 things here?")
    f.reject("s", ["too short", "no leading question word/modal"], "Really?")
    out = "\n".join(f.render())
    assert "contains digit" in out and out.count("e.g.") == 4 and "support" in out


def test_extractor_seam_rules_and_model_stub():
    turns = mp.turns_of(real("Guest: Does the product connect to our existing document storage?", "Rep: " + ANSWER))
    call = ex.ParsedCall(uuid.uuid4(), turns, {"rep alpha"}, {"guest beta"}, True)
    pairs = asyncio.run(ex.RulesExtractor().extract(call))
    assert len(pairs) == 1 and pairs[0].method == "rules" and pairs[0].source == "meeting"
    assert isinstance(ex.extractor(), ex.RulesExtractor) and ex.EXTRACTOR == "rules"
    with pytest.raises(NotImplementedError):
        asyncio.run(ex.ModelExtractor().extract(call))
