"""The AI answers drafter ('Mkt v2 AI Answer', slot marketing.agent.ai-answer): the input is the contract's, refusals come before any call, the answer reads as a draft. Pure: no database, no network, nothing sent."""
from __future__ import annotations

import json

import pytest

from gtm.modules.content_sequences import v2_registry

v2_registry.load()  # in the registry's own order (importing v2_hands first re-orders the registrations and breaks tests that run after this file)

from gtm.modules.content_sequences import v2_ai_answer, v2_hands, v2_inputs  # noqa: E402
from gtm.modules.content_sequences.v2_specs import SPECS

BRIEF = {"topic": "Why do implementations run late?", "reader": "VP of Professional Services", "angle": "Repeated manual configuration", "cta": "See how Beacon works", "proof_points": ["Beacon is an AI implementation platform"],
         "notes": "internal", "timing": "x", "planned_on": "2026-11-23", "by_hand": True}
OLD = {"approved_facts": [{"fact_id": "u1", "text": "Beacon is an AI implementation platform", "source_id": "s"}], "client_permissions": [], "voice_style": "founder", "site_map": [{"u": "x"}], "source_library": [{"url": "https://beacon.li"}],
       "own_pages": [{"url": "https://beacon.li/implementation", "title": "Implementation", "summary": "How it works"}, {"url": "ftp://nope", "title": "x"}, {"title": "no url"}]}


def _src(**more) -> v2_inputs.Source:
    brief = more.pop("brief", BRIEF)
    return v2_inputs.Source(channel="AI answers (AEO)", channel_type="ai_answers", step="draft", brief=brief, theme="T", kind="article", old=more.pop("old", OLD), **more)


def test_the_agent_is_registered_with_the_contracts_keys_and_no_other_reader_takes_its_answer():
    assert v2_ai_answer.NAME == "ai-answer" and v2_registry.WORKFLOWS["ai-answer"].build is not None and SPECS["ai-answer"].fmt == "answer"
    for gone in ("notes", "site_map", "source_library"):
        assert gone not in json.dumps(v2_ai_answer.build(_src()))
    out = {"status": "succeeded"}
    parsed = {"workflow": "Mkt v2 AI Answer", "status": "succeeded", "errors": []}
    result = {"title": "T", "body_md": "A short answer.", "answer_md": "A short answer."}
    drafted = v2_hands._ai_answer_read(parsed, result, out)  # noqa: SLF001
    assert drafted["draft"]["body"] == "A short answer."
    assert "draft" not in v2_hands._community_read(parsed, result, out) and "draft" not in v2_hands._longform_read(parsed, result, out)  # noqa: SLF001


def test_the_input_is_exactly_the_contracts_shape():
    out = v2_ai_answer.build(_src())
    assert set(out) <= set(SPECS["ai-answer"].keys) and not v2_inputs.missing(SPECS["ai-answer"], out)
    assert out["format"] == "answer" and out["limits"] == {"min_words": 150, "max_words": 600} and out["channel"] == "AI answers (AEO)"
    assert set(out["brief"]) == {"topic", "reader", "angle", "proof_points", "call_to_action"} and out["brief"]["call_to_action"] == "See how Beacon works"
    assert out["own_pages"] == [{"url": "https://beacon.li/implementation", "title": "Implementation", "summary": "How it works"}]  # only http(s) pages with a url
    assert set(out["approved_facts"][0]) == {"id", "fact", "customer", "one_customer_only"} and "voice_style" not in out and out["client_permissions"] == []  # the scope travels with each fact
    assert v2_inputs.size_of(out) < 40_000


def test_no_call_to_action_sends_none_and_no_known_page_sends_an_empty_list():
    out = v2_ai_answer.build(_src(brief={k: v for k, v in BRIEF.items() if k != "cta"}, old={**OLD, "own_pages": None}))
    assert "call_to_action" not in out["brief"] and out["own_pages"] == []


@pytest.mark.parametrize("missing", ["topic", "reader", "angle", "proof_points"])
def test_each_of_the_four_brief_fields_is_required_and_named_before_any_call(missing):
    brief = {k: v for k, v in BRIEF.items() if k != missing}
    src = v2_inputs.Source(channel="AI answers (AEO)", channel_type="ai_answers", step="draft", brief=brief, theme=None, kind="article", old=OLD)  # no theme: the topic cannot fall back to it
    with pytest.raises(v2_inputs.Refused) as why:
        v2_ai_answer.build(src)
    assert f"brief.{missing}" in str(why.value) and "Not sent to Studio" in str(why.value)


def test_the_answer_reads_as_a_draft_and_the_reasons_it_must_not_go_on_are_named():
    src = _src()
    good = v2_ai_answer.read({"answer_md": "Implementations run late because setup repeats. See [how](https://beacon.li/implementation).", "word_count": 12, "claims_used": [{"claim": "F1"}], "open_questions": ["Which team?"]}, src)
    assert good is not None and good.problems == [] and "Length: 12 words" in good.history and "Claims used: F1" in good.history and good.title == "Why do implementations run late?"
    assert v2_ai_answer.read({"title": "x"}, src) is None and v2_ai_answer.read(None, src) is None
    bad = v2_ai_answer.read({"answer_md": "Go to https://other.example/page now.", "truncated": True, "markers_left": ["[to confirm]"]}, src)
    assert bad is not None and len(bad.problems) == 3 and "cut off" in bad.problems[0] and "other.example" in bad.problems[2]


def test_each_approved_fact_goes_with_its_customer_and_its_limits_and_a_beacon_wide_fact_says_so():
    old = {**OLD, "approved_facts": [{"fact_id": "u1", "text": "Acme cut onboarding to 6 weeks", "source_id": "s1"}, {"fact_id": "u2", "text": "Beacon is an AI implementation platform", "source_id": "s2"}],
           "claims_audit_inputs": {"facts": [{"fact_id": "u1", "expires_on": "2027-01-31", "approved_wording": "x", "display_name": "Acme"}], "permissions": []},
           "client_permissions": [{"client": "Acme", "name_ok": True, "quote_ok": False, "numbers_ok": True, "logo_ok": False, "notes": ["Case study only", "No logo"]}]}
    out = v2_ai_answer.build(_src(old=old))
    acme, wide = out["approved_facts"]
    assert acme["id"] == "F1" and acme["customer"] == "Acme" and acme["one_customer_only"] is True and acme["scope"] == "Case study only; No logo" and acme["expires_on"] == "2027-01-31"
    assert acme["permissions"] == {"name_ok": True, "quote_ok": False, "numbers_ok": True, "logo_ok": False}
    assert wide["customer"] is None and wide["one_customer_only"] is False and "scope" not in wide and "permissions" not in wide
    assert "u1" not in json.dumps(out)  # the CRM's own ids stay home: Studio sees F1, F2


def test_the_beacon_pages_the_answer_may_link_to_go_with_it_up_to_forty():
    pages = [{"url": f"https://beacon.li/p{i}", "title": f"Page {i}", "summary": ""} for i in range(60)]
    out = v2_ai_answer.build(_src(old={**OLD, "own_pages": pages}))
    assert len(out["own_pages"]) == 40 and set(out["own_pages"][0]) == {"url", "title", "summary"}
