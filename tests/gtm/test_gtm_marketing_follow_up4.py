"""Marketing follow-up 4: (43) "press Draft now" says where the button is on every screen but Sequences; (44) the writer is told "You write it" and a stored "Studio finished but sent back no draft text" reads
"The agent returned no text"; (45) a "Done when" line never shrinks to a vague two words. The base wording is the same on every surface; the location suffix is the ONE allowed difference."""
from __future__ import annotations

import pytest

from gtm.modules.content_sequences import next_action, piece_next
from gtm.modules.myday import marketing_words as words
from tests.gtm.test_gtm_content_review_fixes import _marketer
from tests.gtm.test_gtm_marketing_follow_up3 import DAY, KINDS, SHAPES, _marketing, _shape  # noqa: F401 (fixture)

WHERE = next_action.DRAFT_NOW_WHERE


def test_the_location_suffix_is_added_off_the_sequences_page_only_and_never_twice():
    t = "Add research notes, then press Draft now (or the daily check starts it)."
    assert next_action.with_location(t, "sequences") == t
    for surface in ("review_send", "my_day", "drawer"):
        out = next_action.with_location(t, surface)
        assert out == f"Add research notes, then press Draft now{WHERE} (or the daily check starts it)."
        assert next_action.with_location(out, surface) == out
    assert next_action.with_location("Nothing to press here.", "drawer") == "Nothing to press here."


def test_a_stored_studio_error_reads_plainly_and_the_record_text_is_untouched():
    assert next_action.plain_stored("The agent couldn't draft this period (Studio finished but sent back no draft text).") == "The agent couldn't draft this period (The agent returned no text)."
    assert "Studio finished" not in next_action.plain_stored("Studio finished but sent back no draft text.")


@pytest.mark.parametrize("surface", ["sequences", "review_send", "my_day", "drawer"])
@pytest.mark.parametrize("viewer", ["writer", "other", "nobody"])
async def test_the_failed_draft_says_you_to_the_writer_and_keeps_one_base_text_on_every_surface(db_session, surface, viewer):
    harika, _ = await _marketer(db_session, name="Harika")
    raghav, _ = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _shape(db_session, "viii_theme_set_agent_failed_draft_task_open", "newsletter", harika, raghav)
    who = {"writer": harika, "other": raghav, "nobody": None}[viewer]
    out = await piece_next.resolved(db_session, piece, DAY, viewer_id=who, surface=surface)
    base = {"writer": "You write it, or press Draft now", "other": "Harika writes it, or presses Draft now", "nobody": "Harika writes it, or presses Draft now"}[viewer]
    assert out.sentence.startswith(f"The agent returned no text. {base}")
    assert "Studio finished" not in out.sentence
    assert out.sentence.removeprefix("The agent returned no text. ").startswith(base)
    assert (WHERE in out.sentence) == (surface != "sequences")
    assert next_action.with_location(out.sentence.replace(WHERE, ""), "sequences") == out.sentence.replace(WHERE, "")  # same base text on every surface


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("kind", KINDS)
async def test_every_kind_and_shape_has_the_same_base_words_on_every_surface_except_the_location(db_session, kind, shape):
    harika, _ = await _marketer(db_session, name="Harika")
    raghav, _ = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _shape(db_session, shape, kind, harika, raghav)
    said = {s: await piece_next.resolved(db_session, piece, DAY, viewer_id=harika, surface=s) for s in ("sequences", "review_send", "my_day", "drawer")}
    texts = {s: (o.sentence if o else None) for s, o in said.items()}
    if texts["sequences"] is None:
        assert all(t is None for t in texts.values())
        return
    assert len({t.replace(WHERE, "") for t in texts.values()}) == 1  # identical but for the suffix
    assert texts["review_send"] == texts["drawer"] == texts["my_day"]
    for t in texts.values():
        assert "Studio finished but sent back no draft text" not in t
    if "press Draft now" in texts["sequences"]:
        assert WHERE not in texts["sequences"] and WHERE in texts["drawer"]
    assert (await piece_next.resolved(db_session, piece, DAY, viewer_id=harika)).sentence == texts["review_send"]  # the default surface is Review & send


async def test_the_late_agent_step_also_says_you_to_the_writer(db_session):
    harika, _ = await _marketer(db_session, name="Harika")
    raghav, _ = await _marketer(db_session, "marketing_head", "Raghav")
    piece, seq, run = await _shape(db_session, "vi_person_draft_task", "newsletter", harika, raghav)
    mine = await piece_next.resolved(db_session, piece, DAY, viewer_id=harika)
    theirs = await piece_next.resolved(db_session, piece, DAY, viewer_id=raghav)
    assert "You draft it" in mine.sentence and "Harika drafts it" in theirs.sentence


def test_a_done_when_line_stays_code_free_and_is_generated_from_stored_text():
    """(45) finding: the line is generated (marketing_words.purpose_of) from the stored 'Done when' text with spec codes removed (Rakesh's no-codes rule), so "Decisions recorded" is what is left of
    "Decisions on B1 6.1 items 1, 2 and 18 recorded". Restoring the codes would break that rule, so it is left as it is."""
    def line(done):
        return words.purpose_of("Record decisions", source=None, entity_type=None, description=None, done_when=done)
    assert line("Decisions on B1 6.1 items 1, 2 and 18 recorded") == "Done when: Decisions recorded"
    assert line("Newsletter sent") == "Done when: Newsletter sent"
