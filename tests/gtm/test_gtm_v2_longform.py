"""Studio v2 Longform: the input built from its contract (not the old 42-key payload), refusals before any call, the answer reader, and the key-names-only dry run. Envelope fixtures follow the Marketing agent's real runs (fx-long-3000-5)."""
from __future__ import annotations

import json

import pytest

from gtm.modules.content_sequences import v2_inputs, v2_longform, v2_results
from gtm.modules.content_sequences.v2_inputs import Refused, Source
from gtm.modules.content_sequences.v2_specs import MAX_CHARS

LONG = "x" * 700
FACTS = [{"fact_id": f"fid-{i}", "text": f"Beacon fact number {i}: {LONG}", "source_id": f"s{i}"} for i in range(120)]  # ~90 000 characters, as in a real run
OLD = {
    "approved_facts": FACTS, "client_permissions": [{"client": "Acme", "name_ok": True}], "voice_style": "founder", "author_voice": {"samples": []}, "byline": {"kind": "author", "name": "Rakesh"},
    "source_library": [{"title": "Beacon home", "url": "https://beacon.li", "summary": LONG}] * 40, "site_map": [{"u": LONG}] * 60, "competitor_claims": [{"claim": "Rival supports SSO"}] * 3, "registry_overlap": [{"r": LONG}] * 20,
    "house_style": {"x": LONG * 5}, "request": {"agent": "pipeline"}, "accounts": [{"a": LONG}] * 20,
}
BRIEF = {"topic": "Why enterprise SaaS implementations run late", "reader": "VP of Professional Services", "angle": "Late go-lives come from repeated manual configuration", "cta": "Book a 30-minute walkthrough",
         "proof_points": ["Implementation work is repeatable across customers"], "notes": "internal note", "timing": "x", "by_hand": True, "planned_on": "2026-11-23"}


def _src(kind="article", channel="Blog articles", old=None, brief=None, **more) -> Source:
    return Source(channel=channel, channel_type="article", step="draft", brief=brief if brief is not None else BRIEF, theme="Encore", kind=kind, old=old if old is not None else OLD, **more)


def test_before_the_old_payload_goes_unchanged_and_is_over_the_limit():
    old_shape = {**OLD, "request": {"agent": "pipeline"}}
    assert len(json.dumps(old_shape, default=str)) >= 60_000  # the failing-before: what Studio refused as too large
    got = v2_inputs.shape("longform", _src())  # integrated: the registry builds it (no more old payload)
    assert got is not None and len(json.dumps(got, default=str)) < 60_000


def test_after_longform_gets_exactly_its_keys_under_the_budget():
    out = v2_longform.build_longform(_src())
    assert set(out) <= set(v2_longform.SPEC.keys) and not v2_longform.missing(v2_longform.SPEC, out)
    assert v2_inputs.size_of(out) <= v2_longform.BUDGET < MAX_CHARS
    for dropped in ("site_map", "source_library", "competitor_claims", "registry_overlap", "request", "accounts", "house_style", "client_permissions", "piece"):
        assert dropped not in out
    assert out["format"] == "article" and out["step"] == "draft" and out["channel"] == "Blog articles" and out["voice_style"] == "founder"
    assert out["limits"] == {"max_words": 2000}
    assert out["brief"] == {"topic": BRIEF["topic"], "reader": BRIEF["reader"], "angle": BRIEF["angle"], "call_to_action": "Book a 30-minute walkthrough", "proof_points": BRIEF["proof_points"]}
    assert "internal note" not in json.dumps(out) and '"timing"' not in json.dumps(out)


def test_facts_are_plain_strings_and_map_back_to_the_crm_ids():
    src = _src()
    out = v2_longform.build_longform(src)
    assert all(isinstance(f, str) for f in out["approved_facts"]) and 0 < len(out["approved_facts"]) < len(FACTS)
    assert src.fact_ids["approved_facts[0]"] == "fid-0" and len(src.fact_ids) == len(out["approved_facts"])


def test_the_switch_sends_id_and_fact_objects(monkeypatch):
    monkeypatch.setattr(v2_longform, "FACTS_AS_OBJECTS", True)
    src = _src()
    out = v2_longform.build_longform(src)
    assert set(out["approved_facts"][0]) == {"id", "fact"} and out["approved_facts"][0]["id"] == "F1" and src.fact_ids["F1"] == "fid-0"


def test_a_normal_piece_is_small():
    small = {**OLD, "approved_facts": FACTS[:3]}
    assert v2_inputs.size_of(v2_longform.build_longform(_src(old=small))) < 20_000


@pytest.mark.parametrize(("kind", "fmt"), [("article", "article"), ("page", "page"), ("pillar", "page"), ("listing", "page"), ("comparison_page", "comparison"), ("case_study", "article")])
def test_format_follows_the_piece_kind(kind, fmt):
    old = {**OLD, "competitor": "Rival Inc"}
    assert v2_longform.build_longform(_src(kind=kind, old=old))["format"] == fmt


@pytest.mark.parametrize(("asked", "sent"), [(500, 2000), (3500, 3500), (4000, 4000), (1500, 2000), (9000, 6000), ("junk", 2000), (None, 2000)])
def test_max_words_is_clamped(asked, sent):
    assert v2_longform.build_longform(_src(brief={**BRIEF, "max_words": asked}))["limits"] == {"max_words": sent}


def test_voice_is_the_authors_samples_else_the_default():
    assert v2_longform.build_longform(_src())["voice"] == v2_longform.DEFAULT_VOICE == {"tone": "plain, direct, no hype", "person": "we"}
    sampled = {**OLD, "author_voice": {"samples": [{"text": "We ship. Then we explain."}]}}
    assert v2_longform.build_longform(_src(old=sampled))["voice"] == {"author": "Rakesh", "samples": ["We ship. Then we explain."]}


def test_a_comparison_names_the_rule_and_the_rivals_claims_and_needs_the_competitor():
    out = v2_longform.build_longform(_src(kind="comparison_page", old={**OLD, "competitor": "Rival Inc"}))
    assert v2_longform.COMPARISON_RULE in out["brief"]["notes"] and "Rival Inc: Rival supports SSO" in out["approved_facts"]
    with pytest.raises(Refused, match="needs a person: name the competitor"):
        v2_longform.build_longform(_src(kind="comparison_page"))


def test_a_pillar_gets_the_go_deep_note():
    assert "pillar" in v2_longform.build_longform(_src(kind="page", channel="Pillar pages"))["brief"]["notes"].lower()


@pytest.mark.parametrize(("gap", "brief", "old"), [
    ("approved_facts", BRIEF, {**OLD, "approved_facts": []}),
    ("brief.angle", {k: v for k, v in BRIEF.items() if k != "angle"}, OLD),
    ("brief.proof_points", {**BRIEF, "proof_points": []}, OLD),
    ("brief.reader", {**BRIEF, "reader": " "}, OLD),
])
def test_a_missing_field_is_named_before_any_call(gap, brief, old):
    with pytest.raises(Refused, match=gap.replace(".", r"\.")) as why:
        v2_longform.build_longform(_src(brief=brief, old=old))
    assert str(why.value).startswith("Not sent to Studio")


def test_an_input_that_cannot_fit_is_refused(monkeypatch):
    monkeypatch.setattr(v2_longform, "BUDGET", 300)
    with pytest.raises(Refused, match="too large"):
        v2_longform.build_longform(_src())


def test_the_dry_run_shows_names_and_sizes_only():
    out = v2_longform.dry_run(_src())
    assert out["refusal"] is None and out["missing"] == [] and set(out["keys"]) <= set(v2_longform.SPEC.keys) and out["total_chars"] <= v2_longform.BUDGET
    assert "Beacon fact" not in json.dumps(out) and all(isinstance(n, int) for n in out["keys"].values())
    assert v2_longform.dry_run(_src(kind="comparison_page"))["refusal"].startswith("Not sent to Studio")


LONGFORM_OK = {
    "workflow": "Mkt v2 Longform", "crm_run_id": "fx-long-3000-5", "status": "succeeded", "errors": [], "contract_version": "1.0",
    "result": {"title": "Why Enterprise SaaS Implementations Run Late, and What Automation Changes", "meta_title": "Why SaaS Implementations Run Late (and the Fix)", "meta_description": "Delays come from repeated manual configuration.",
               "answer_first": "Enterprise SaaS implementations run late because the same configuration work repeats.", "sections": [{"index": 1, "h2": "Why?", "body_md": "Because.", "word_count": 269}],
               "faq": [{"q": "Why?", "a": "Because."}] * 7, "body_md": "Enterprise SaaS implementations run late because the same configuration work repeats.\n\n## Why?\n\nBecause. [to confirm] the number.", "word_count": 3378,
               "claims_used": [{"claim": "c", "source": "approved_facts[1]"}] * 52, "open_questions": ["No sources with URLs were provided."], "truncated": False},
    "usage": {"sections_planned": 15, "sections_ok": 15, "agent_calls": 16, "words": 3378},
}


def test_the_reader_takes_the_draft_and_notes_what_came_with_it():
    env = v2_results.unwrap(LONGFORM_OK)
    draft = v2_longform.READERS["longform"](env.result, env.status, env.errors)
    assert draft.title.startswith("Why Enterprise SaaS") and draft.body.startswith("Enterprise SaaS implementations run late")
    for line in ("Meta title: Why SaaS", "Meta description: Delays", "Answer first:", "Length: 3378 words", "FAQ: 7", "Claims used: 52", "Open questions: No sources", "Markers left in the text: [to confirm]"):
        assert line in draft.history
    assert draft.markers_left == ["[to confirm]"] and not draft.truncated


def test_the_reader_flags_a_cut_off_draft_and_a_partial_and_returns_none_without_a_body():
    cut = {**LONGFORM_OK["result"], "truncated": True}
    assert "may be cut off" in v2_longform.read_longform(cut).history
    assert "Studio said: output: meta_description over 155 characters" in v2_longform.read_longform(cut, "partial", ["output: meta_description over 155 characters"]).history
    assert v2_longform.read_longform({"title": "t"}) is None and v2_longform.read_longform(None) is None and v2_longform.read_longform({"body_md": "  "}) is None


CLAIMS = ["Implementation work is repeatable across customers", "Automation removes manual configuration steps"]


def _only_text(**more) -> dict:
    return {**{k: v for k, v in BRIEF.items() if k != "proof_points"}, "proof_text": CLAIMS, **more}


def test_proof_text_alone_builds_the_proof_points_and_passes_the_gate():
    out = v2_longform.build_longform(_src(brief=_only_text()))  # before: Refused 'missing brief.proof_points' (the ticked labels were the only source read)
    assert out["brief"]["proof_points"] == CLAIMS
    run = type("Run", (), {"brief": _only_text(), "theme": None, "notes": None, "agent_state": None, "agent_message": None})()
    assert v2_inputs.sketch_gap(run, "longform", "article", "T", "Blog articles") is None  # the real binding's pre-send gate


def test_proof_text_wins_over_labels_and_labels_alone_still_work_and_neither_is_refused_by_name():
    assert v2_longform.build_longform(_src(brief=_only_text(proof_points=["Approved customer numbers"])))["brief"]["proof_points"] == CLAIMS
    assert v2_longform.build_longform(_src(brief={**BRIEF, "proof_text": []}))["brief"]["proof_points"] == BRIEF["proof_points"]
    with pytest.raises(Refused, match=r"missing brief\.proof_points"):
        v2_longform.build_longform(_src(brief=_only_text(proof_text=[" "], proof_points=[])))
    run = type("Run", (), {"brief": {**BRIEF, "proof_points": [], "proof_text": []}, "theme": None, "notes": None})()
    assert "brief.proof_points" in (v2_inputs.sketch_gap(run, "longform", "article", "T", "Blog articles") or "")


NOTES = "Rival's pricing page lists three tiers.\n\n  Rival's docs say SSO is Enterprise only.  \n\nRival's pricing page lists three tiers."


def test_rival_blocks_come_after_the_crms_facts_and_are_the_first_trimmed_when_the_facts_fill_the_room():
    brief = {**BRIEF, "competitor": "Rival Inc", "competitor_notes": NOTES}
    out = v2_longform.build_longform(_src(kind="comparison_page", brief=brief))  # OLD: ~90 000 characters of facts
    assert v2_inputs.size_of(out) <= v2_longform.BUDGET and out["approved_facts"][0].startswith("Beacon fact number 0")


def test_a_comparison_reads_the_slot_briefs_competitor_and_notes_and_the_research():
    brief = {**BRIEF, "competitor": "Rival Inc", "competitor_notes": NOTES}
    out = v2_longform.build_longform(_src(kind="comparison_page", brief=brief, old={k: v for k, v in OLD.items() if k != "competitor_claims"}))  # only competitor + competitor_notes
    assert v2_longform.COMPARISON_RULE in out["brief"]["notes"]
    rivals = [f for f in out["approved_facts"] if f.startswith("Rival Inc: ")]
    assert rivals == ["Rival Inc: Rival's pricing page lists three tiers.", "Rival Inc: Rival's docs say SSO is Enterprise only."]  # one per block, trimmed, deduped
    both = v2_longform.build_longform(_src(kind="comparison_page", brief=brief, old={**OLD, "approved_facts": FACTS[:5], "competitor_research": ["Rival ships a Slack app.", {"summary": "Rival SOC 2 is in progress."}, {"x": 1}]}))
    rivals = [f for f in both["approved_facts"] if f.startswith("Rival Inc: ")]
    assert rivals[0] == "Rival Inc: Rival supports SSO" and rivals[-2:] == ["Rival Inc: Rival ships a Slack app.", "Rival Inc: Rival SOC 2 is in progress."] and len(rivals) == len(set(rivals))
    assert [f for f in v2_longform.build_longform(_src(kind="comparison_page", brief=brief, old={**OLD, "approved_facts": FACTS[:5], "competitor_research": "One block of research."}))["approved_facts"] if "research" in f] == ["Rival Inc: One block of research."]


def test_no_competitor_anywhere_still_refuses_and_other_pieces_ignore_the_keys():
    with pytest.raises(Refused, match="needs a person: name the competitor"):
        v2_longform.build_longform(_src(kind="comparison_page", brief={**BRIEF, "competitor_notes": NOTES}))
    out = v2_longform.build_longform(_src(brief={**BRIEF, "competitor": "Rival Inc", "competitor_notes": NOTES}, old={**OLD, "competitor_research": "text"}))  # an article
    assert not any("Rival Inc" in f for f in out["approved_facts"]) and v2_longform.COMPARISON_RULE not in out["brief"].get("notes", "")
