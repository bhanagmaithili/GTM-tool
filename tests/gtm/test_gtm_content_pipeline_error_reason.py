"""When Studio's drafter has nothing to write (no approved facts covering the theme, no sources, no research) it answers status error with a reason and the run ends partial. The run's message names that reason
in Studio's own words instead of only "the pipeline only partly finished". Studio is never called."""
from __future__ import annotations

from gtm.modules.content_sequences import pipeline

REASON = "No approved facts cover this theme, so there is nothing safe to write from."


def test_a_partial_answer_names_the_reason_in_errors():
    assert pipeline.failure({"status": "partial", "errors": [REASON], "draft": None}) == f"the pipeline only partly finished: {REASON}"


def test_the_reason_inside_the_draft_agents_empty_answer_is_not_lost():
    found = {"status": "partial", "draft": {"status": "error", "draft": None, "reason": REASON}, "errors": []}
    assert pipeline.failure(found) == f"the pipeline only partly finished: {REASON}"


def test_an_error_object_shows_its_reason_text_not_json():
    assert pipeline.failure({"status": "failed", "errors": [{"step": "draft", "reason": REASON}]}) == f"the pipeline failed: {REASON}"
    assert pipeline.failure({"status": "partial", "errors": [{"message": "No research was supplied."}]}) == "the pipeline only partly finished: No research was supplied."


def test_the_same_reason_said_twice_is_shown_once_and_several_are_joined():
    found = {"status": "partial", "reason": REASON, "errors": [REASON, "No research was supplied."], "draft": {"status": "error", "draft": None, "reason": REASON}}
    assert pipeline.failure(found) == f"the pipeline only partly finished: {REASON}; No research was supplied."


def test_a_partial_callback_whose_answer_says_succeeded_still_names_the_reason():
    found = {"status": "succeeded", "draft": {"status": "error", "draft": None, "reason": REASON}}
    assert pipeline.failure(found) is None  # the answer itself does not say failed or partial
    assert pipeline.partly(found) == f"the pipeline only partly finished: {REASON}"  # but the callback said partial, and the reason still shows


def test_no_reason_keeps_the_old_words_and_a_real_draft_is_untouched():
    assert pipeline.failure({"status": "partial"}) == "the pipeline only partly finished"
    assert pipeline.failure({"status": "failed", "errors": []}) == "the pipeline failed"
    assert pipeline.failure({"status": "succeeded", "draft": {"title": "T", "body": "Words."}}) is None
    assert pipeline.failure(None) == "Studio's answer could not be read"
    assert pipeline.partly(None) == "the pipeline only partly finished"


def test_a_reason_is_cut_to_a_readable_length_and_odd_shapes_never_raise():
    assert len(pipeline.failure({"status": "partial", "errors": ["x" * 900]}) or "") < 460
    for odd in ({"status": "partial", "errors": "text"}, {"status": "partial", "errors": [None, 5, {}]}, {"status": "partial", "draft": ["a"], "reason": 3}):
        assert pipeline.failure(odd).startswith("the pipeline only partly finished")
