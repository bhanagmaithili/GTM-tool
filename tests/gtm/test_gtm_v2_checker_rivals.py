"""The long Checker gets a Comparison page's typed rival research as approved facts, the same blocks the Longform drafter was given (Marketing agent, piece d6d25ff0: 'claims' failed because the rival's statements, typed in
brief.competitor_notes, matched no approved fact). Own facts first, rival blocks after, within the budget; no notes, no blocks; any other format untouched. Pure: no database, no Studio call."""
from __future__ import annotations

from gtm.modules.content_sequences import v2_checker, v2_longform
from gtm.modules.content_sequences.v2_inputs import Source

BODY = "Beacon versus Whatfix.\n\nWhatfix is a digital adoption platform with in-app guidance and self-help widgets."
FACTS = [{"fact_id": f"id-{i}", "text": f"Beacon fact number {i}.", "source_id": f"s{i}"} for i in range(1, 4)]
NOTES = "Whatfix is a digital adoption platform.\n\nWhatfix offers in-app guidance and self-help widgets.\n\nWhatfix includes product analytics."
BRIEF = {"topic": "Beacon vs Whatfix", "reader": "VP of Professional Services", "angle": "Execution versus guidance", "cta": "Book a walkthrough", "proof_points": ["Beacon executes work inside the product"],
         "competitor": "Whatfix", "competitor_notes": NOTES}  # fmt: skip


def _src(kind="comparison_page", brief=BRIEF, **old) -> Source:
    base = {"approved_facts": FACTS, "client_permissions": [], "piece": {"title": "Beacon vs Whatfix", "body": BODY, "kind": kind, "channel": "Comparison pages"}, **old}
    return Source(channel="Comparison pages", channel_type="article", step="recheck", brief=brief, kind=kind, old=base)


def test_the_checker_input_is_the_own_facts_plus_the_rival_blocks_failing_on_main_where_it_was_the_own_facts_only():
    # On main the list is exactly the three own facts (this fails there); now it is those three plus the three rival blocks.
    out = v2_checker.build(_src())
    assert out["approved_facts"][:3] == [f["text"] for f in FACTS] and len(out["approved_facts"]) == 6


def test_a_comparison_page_sends_the_typed_rival_blocks_after_the_own_facts_prefixed_with_the_rival():
    src = _src()
    out = v2_checker.build(src)
    assert out["format"] == "comparison" and out["approved_facts"][:3] == [f["text"] for f in FACTS]
    assert out["approved_facts"][3:] == [f"Whatfix: {b}" for b in NOTES.split("\n\n")]
    assert out["approved_facts"][3:] == [f for f in v2_longform.build_longform(_src())["approved_facts"] if f.startswith("Whatfix:")]  # the SAME blocks the drafter had
    assert set(src.fact_ids) == {"approved_facts[0]", "approved_facts[1]", "approved_facts[2]"}  # a rival block has no CRM fact id


def test_a_claim_the_notes_support_has_a_fact_to_match_and_the_crms_claims_and_research_blocks_come_too():
    out = v2_checker.build(_src(competitor_claims=[{"text": "Whatfix has a Chrome extension."}], competitor_research=["Whatfix sells to HR teams."]))
    facts = out["approved_facts"]
    assert "Whatfix: Whatfix offers in-app guidance and self-help widgets." in facts and "Whatfix: Whatfix has a Chrome extension." in facts and "Whatfix: Whatfix sells to HR teams." in facts
    assert facts.index("Whatfix: Whatfix has a Chrome extension.") > 2  # after the CRM's own facts


def test_no_notes_no_rival_blocks():
    brief = {k: v for k, v in BRIEF.items() if k != "competitor_notes"}
    assert v2_checker.build(_src(brief=brief))["approved_facts"] == [f["text"] for f in FACTS]


def test_other_formats_are_unchanged_even_when_the_brief_carries_rival_notes():
    for kind in ("article", "page", "case_study_not_this"):
        if not v2_checker.handles(kind):
            continue
        assert v2_checker.build(_src(kind))["approved_facts"] == [f["text"] for f in FACTS]


def test_the_budget_trim_keeps_the_own_facts_first_and_skips_the_blocks_that_do_not_fit(monkeypatch):
    monkeypatch.setattr(v2_checker, "BUDGET", 1_400)
    big = {**BRIEF, "competitor_notes": "Whatfix short note.\n\n" + "Whatfix long note " * 200}
    out = v2_checker.build(_src(brief=big))
    assert out["approved_facts"][:3] == [f["text"] for f in FACTS] and out["approved_facts"][3:] == ["Whatfix: Whatfix short note."]
    assert v2_checker.size_of(out) <= 1_400


def test_the_object_switch_numbers_the_rival_blocks_after_the_own_facts(monkeypatch):
    monkeypatch.setattr(v2_checker, "FACTS_AS", "objects")
    facts = v2_checker.build(_src())["approved_facts"]
    assert [f["id"] for f in facts] == [f"F{i}" for i in range(1, 7)] and facts[3]["fact"].startswith("Whatfix: ")
