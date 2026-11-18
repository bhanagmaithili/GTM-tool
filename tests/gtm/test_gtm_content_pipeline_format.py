"""The Content Pipeline call names the piece kind the way Studio's format branch reads it (article, page, comparison; a comparison_page goes as comparison), and the answer's draft is taken in whatever
shape the draft agents send it. Studio is never called."""
from __future__ import annotations

import json

import pytest

from gtm.modules.content_sequences import pipeline

BASE = {"channel": "Comparison pages", "program": "A Be found", "theme": "Beacon vs a rival", "request_id": "r-1", "due_hint": "2026-11-17", "requested_by": "Harika"}
PAGE_DRAFT = {"meta_title": "T", "meta_description": "D", "slug": "s", "h1": "Pillar H1", "answer_first": "Answer.", "sections": [{"h2": "A", "body_md": "Body [S:fact:1]"}], "faq": [{"q": "Q?", "a": "A."}], "cta_blocks": [], "internal_links": [], "schema_hint": "Article"}


@pytest.mark.parametrize("kind,word", [("comparison_page", "comparison"), ("page", "page"), ("article", "article"), ("Comparison_Page", "comparison"), (" article ", "article"), (None, ""), ("listing", "page"), (" Listing ", "page"), ("post", "post"), ("founder_post", "founder_post"), ("video", "script"), (" Video ", "script")])
def test_the_piece_kind_goes_to_studio_as_the_word_its_format_branch_reads(kind, word):
    assert pipeline.studio_format(kind) == word


@pytest.mark.parametrize("kind,word", [("comparison_page", "comparison"), ("page", "page"), ("article", "article"), ("listing", "page"), ("video", "script")])
async def test_format_and_request_asset_type_carry_the_same_studio_word(db_session, kind, word):
    got = await pipeline.payload(db_session, None, asset_type=kind, notes=None, **BASE)
    assert got["format"] == word and got["request"]["asset_type"] == word
    assert got["request"]["channel"] == "Comparison pages" and got["request"]["theme"] == "Beacon vs a rival"  # nothing else about the call changed


def test_a_pages_answer_keeps_its_whole_draft_agent_answer_as_the_body_exactly_as_before():
    answer = {"status": "succeeded", "draft": {"status": "ok", "format": "page", "title": "Pillar title", "draft": PAGE_DRAFT, "claims": [], "to_confirm": [], "open_questions": []}, "check": {"verdict": "pass"}}
    drafts, _ = pipeline.draft_of(answer)
    assert len(drafts) == 1 and drafts[0]["title"] == "Pillar title" and json.loads(drafts[0]["body"]) == PAGE_DRAFT


def test_a_plain_text_draft_with_a_body_key_is_unchanged():
    drafts, notes = pipeline.draft_of({"draft": {"title": "Encore", "body": "We cut onboarding."}, "brief": {"title": "B"}, "check": {"verdict": "pass"}})
    assert drafts == [{"title": "Encore", "body": "We cut onboarding.", "check": json.dumps({"verdict": "pass"})}] and notes == json.dumps({"title": "B"})


def test_a_comparison_draft_that_sends_the_structured_fields_directly_in_draft_lands_as_that_json_with_the_h1_as_title():
    comparison = {"h1": "Beacon vs a rival", "answer_first": "Short answer.", "sections": [{"h2": "Pricing", "body_md": "Words."}], "faq": [{"q": "Q?", "a": "A."}], "verdict": "Beacon for implementation-led teams"}
    drafts, _ = pipeline.draft_of({"draft": comparison})
    assert len(drafts) == 1 and drafts[0]["title"] == "Beacon vs a rival" and json.loads(drafts[0]["body"]) == comparison  # the verdict and any other field stay in the body


@pytest.mark.parametrize("found", [{}, {"draft": None}, {"draft": ""}, {"draft": {}}, {"draft": []}, {"draft": {"foo": "bar"}}, {"draft": 5}, {"draft": {"sections": []}}, {"draft": {"title": "only a title"}}])
def test_an_answer_with_no_draft_text_lands_nothing_and_never_raises(found):
    assert pipeline.draft_of(found) == ([], None)


def test_an_answer_that_is_not_a_dict_never_raises():
    assert pipeline.draft_of(None) == ([], None)  # type: ignore[arg-type]
    assert pipeline.draft_of("text") == ([], None)  # type: ignore[arg-type]
