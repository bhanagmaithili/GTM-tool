"""Hand H2: the community-answer drafter's input builder and reader (gtm/modules/content_sequences/v2_community.py), against envelopes shaped like the contract's real sample answer. Nothing is sent."""
from __future__ import annotations

import pytest

from gtm.modules.content_sequences import v2_community as vc
from gtm.modules.content_sequences import v2_inputs, v2_results
from gtm.modules.content_sequences.v2_inputs import Refused, Source

ANSWER = ("Slipping go-lives usually come from the same few things, so start by finding which phase slips most. Then look at how much configuration is repeated by hand for each customer.")
THREAD = {"title": "How do you stop SaaS implementations from slipping?", "body": "Our PS team keeps missing go-live dates. What do you do?", "community": "r/CustomerSuccess", "url": "https://www.reddit.com/r/CustomerSuccess/comments/abc/x/"}
FACTS = [{"fact_id": f"fact-{n}", "text": f"Approved fact number {n} about Beacon"} for n in range(1, 4)]
OK = {"workflow": "Mkt v2 Community Answer Drafter", "crm_run_id": "real-community-1", "status": "succeeded", "errors": [], "contract_version": "1.0",
      "result": {"answer_md": ANSWER, "key_points": ["Diagnose which phase slips most"], "disclosure_note": "The draft mentions Beacon. The poster must state that they work at Beacon.", "word_count": 31, "has_link": False,
                 "claims_used": [{"claim": "Beacon is an AI implementation automation platform", "source": "F1"}], "open_questions": [], "markers_left": False, "truncated": False}, "usage": {"agent_calls": 1}}


def src(**brief) -> Source:
    return Source(channel="Community answers", channel_type="community_answer", brief=brief, old={"approved_facts": FACTS})


def test_build_carries_the_thread_limits_and_facts_and_nothing_else():
    out = vc.build(src(thread=THREAD))
    assert out["format"] == "community" and out["thread"] == THREAD and out["allow_links"] is False and out["limits"] == {"max_words": 220}
    assert [f["id"] for f in out["approved_facts"]] == ["F1", "F2", "F3"]
    assert set(out) <= set(v2_inputs.SPECS["community-answer"].keys) and "brief" not in out
    assert v2_inputs.size_of(out) < vc.LIMIT


def test_flat_fields_and_the_old_topic_notes_fallback():
    flat = vc.build(src(thread_title="T", thread_body="B", thread_community="r/x", thread_url="https://r.example/t"))
    assert flat["thread"] == {"title": "T", "body": "B", "community": "r/x", "url": "https://r.example/t"}
    assert vc.build(Source(channel="Reddit and communities", brief={"topic": "T2"}, notes="B2", old={"approved_facts": FACTS}))["thread"] == {"title": "T2", "body": "B2"}


def test_a_pasted_word_is_not_sent_as_an_address():
    assert "url" not in vc.build(src(thread={**THREAD, "url": "see the thread"}))["thread"]


@pytest.mark.parametrize("brief", [{}, {"thread": {"title": "only a title"}}, {"thread": {"body": "only a body"}}])
def test_no_thread_is_refused_before_any_call(brief):
    with pytest.raises(Refused, match="paste the thread"):
        vc.build(src(**brief))


def test_no_approved_facts_is_refused_naming_the_field():
    with pytest.raises(Refused, match="approved_facts"):
        vc.build(Source(channel="Community answers", brief={"thread": THREAD}, old={}))


def test_links_are_off_unless_the_brief_says_true_and_words_stay_in_studios_bounds():
    assert vc.build(src(thread=THREAD, allow_links="yes"))["allow_links"] is False
    assert vc.build(src(thread=THREAD, allow_links=True))["allow_links"] is True
    assert [vc.build(src(thread=THREAD, max_words=w))["limits"]["max_words"] for w in (10, 150, 900, True, "300")] == [220, 150, 220, 220, 220]


def test_a_huge_thread_is_cut_and_stays_under_the_budget():
    out = vc.build(src(thread={**THREAD, "body": "word " * 20_000}))
    assert len(out["thread"]["body"]) == vc.BODY_CAP and v2_inputs.size_of(out) < vc.LIMIT


SLOT_BRIEF = {"reader": "VP Professional Services", "angle": "How-to", "cta": "Book a demo", "proof_points": ["Case study"], "proof_text": ["Cut go-live time by 38% across 12 customers"], "notes": "the pasted thread"}


def test_check_input_is_the_answer_in_community_format_with_the_slots_own_brief():
    out = vc.build_check(src(thread=THREAD, **SLOT_BRIEF), ANSWER)
    assert out["format"] == "community" and out["piece"] == {"body_md": ANSWER} and out["limits"] == {"max_words": 220} and out["approved_facts"]
    assert out["brief"] == {"topic": THREAD["title"], "reader": "VP Professional Services", "angle": "How-to", "call_to_action": "Book a demo", "proof_points": ["Cut go-live time by 38% across 12 customers"]}  # the brief the draft used, proof text first; the CRM's notes never go
    with pytest.raises(Refused, match="piece.body_md"):
        vc.build_check(src(thread=THREAD, **SLOT_BRIEF), "  ")


@pytest.mark.parametrize("gone", ["reader", "angle", "proof_points"])
def test_a_check_without_the_slots_reader_angle_or_proof_points_is_refused_by_name_before_any_call(gone):
    brief = {k: v for k, v in SLOT_BRIEF.items() if k not in (gone, "proof_text" if gone == "proof_points" else "")}
    with pytest.raises(Refused, match=f"brief.{gone}"):
        vc.build_check(src(thread=THREAD, **brief), ANSWER)  # (Studio's own reply was 'brief: reader | brief: angle | brief: proof_points')


def test_a_slot_made_community_piece_is_checked_through_the_registry_with_the_slots_brief():
    out = v2_inputs.shape("checker-short-formats", Source(channel="Community answers", step="recheck", brief={"thread": THREAD, **SLOT_BRIEF}, old={"approved_facts": FACTS, "piece": {"title": "t", "body": ANSWER}}))
    assert out["brief"]["reader"] == "VP Professional Services" and out["brief"]["proof_points"] and out["piece"]["body_md"] == ANSWER and out["format"] == "community"


def test_the_real_answer_becomes_a_draft_with_the_disclosure_kept():
    got = vc.read(OK["result"], src(thread=THREAD))
    assert got and got.body == ANSWER and got.title == THREAD["title"] and got.problems == [] and not got.truncated
    assert "The poster must state that they work at Beacon" in got.history and "Key points: Diagnose" in got.history and "Length: 31 words" in got.history and got.disclosure_note.startswith("The draft mentions Beacon")


def test_before_this_module_the_social_reader_found_no_draft_in_a_community_answer():
    assert v2_results.draft_from(OK["result"]) is None and vc.read(OK["result"]) is not None


def test_a_link_nobody_allowed_is_a_problem_and_an_allowed_one_is_not():
    linked = {**OK["result"], "has_link": True, "answer_md": ANSWER + " See https://beacon.li/guide"}
    assert vc.read(linked, src(thread=THREAD)).problems == ["The answer has a link, and links are not allowed for this thread."]
    assert vc.read(linked, src(thread=THREAD, allow_links=True)).problems == []
    assert vc.read({**OK["result"], "answer_md": ANSWER + " see beacon.li/guide"}, src(thread=THREAD)).problems  # an address in the text counts even when Studio said has_link false


def test_cut_off_leftover_markers_and_empty_are_problems():
    assert vc.read({**OK["result"], "truncated": True}, src(thread=THREAD)).problems == ["The answer may be cut off."]
    assert "[to confirm]" in vc.read({**OK["result"], "markers_left": ["[to confirm]"]}, src(thread=THREAD)).problems[0]
    assert vc.read({**OK["result"], "answer_md": " "}, src(thread=THREAD)).problems == ["The drafter returned no answer text."]


@pytest.mark.parametrize("bad", [None, {}, {"posts": [{"text": "x"}]}, {"answer_md": None}, "text"])
def test_odd_results_read_as_none_and_never_raise(bad):
    assert vc.read(bad) is None


def test_the_checkers_answer_is_read_like_every_short_format():
    got = vc.read_check({"verdict": "warn", "checks": [{"id": "links", "result": "warn", "detail": "one link"}], "claims": [], "open_questions": []})
    assert got and got.verdict == "flag" and vc.read_check({}) is None


def test_limits_are_the_workflows_own_and_do_not_use_the_old_flat_budget():
    assert (vc.LIMIT, vc.CHECK_LIMIT) == (40_000, 80_000)
    many = [{"fact_id": f"f{n}", "text": "x" * 900} for n in range(60)]  # about 54 000 characters of facts: trimmed to fit, input between the old 20 000 and the new 40 000 is allowed
    out = vc.build(Source(channel="Community answers", brief={"thread": THREAD}, old={"approved_facts": many}))
    assert 20_000 < v2_inputs.size_of(out) <= vc.LIMIT
