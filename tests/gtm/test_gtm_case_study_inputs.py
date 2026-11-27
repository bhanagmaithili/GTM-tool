"""A case study slot keeps the PCS team's inputs on its brief and the writer reads them as the team's own words (never as approved facts); any other slot sends nothing extra."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from gtm.modules.content_plan.schemas import CaseStudyInputs, SlotBrief
from gtm.modules.content_sequences import v2_longform
from gtm.modules.content_sequences.v2_common import Source

CASE = {"customer_context": "A mid-size SaaS vendor onboarding enterprise clients.", "implementation_notes": "Automated the configuration phase; two rounds of UAT.", "verified_metrics": ["Go-live cut from 14 to 9 weeks", "  Support tickets down 30%  ", ""]}


def test_the_inputs_are_trimmed_and_limited():
    kept = CaseStudyInputs(**CASE)
    assert kept.verified_metrics == ["Go-live cut from 14 to 9 weeks", "Support tickets down 30%"]
    with pytest.raises(ValidationError):
        CaseStudyInputs(verified_metrics=["x" * 301])
    with pytest.raises(ValidationError):
        CaseStudyInputs(verified_metrics=["a"] * 11)
    assert SlotBrief().case_study is None


def test_a_case_study_brief_carries_the_teams_inputs_in_the_writers_notes_with_a_caveat():
    brief = v2_longform.brief_of(Source(channel="Case studies", brief={"topic": "How a vendor cut go-live time", "reader": "VP of Professional Services", "case_study": CASE}))
    notes = brief["notes"]
    assert "Customer context: A mid-size SaaS vendor" in notes and "Implementation notes: Automated the configuration phase" in notes
    assert "Results the team checked: Go-live cut from 14 to 9 weeks; Support tickets down 30%" in notes
    assert "not approved client facts" in notes and "approved facts" in notes


def test_any_other_slot_and_an_empty_case_study_send_nothing_extra():
    assert "notes" not in v2_longform.brief_of(Source(channel="Blog articles", brief={"topic": "A topic"}))
    assert "notes" not in v2_longform.brief_of(Source(channel="Case studies", brief={"topic": "A topic", "case_study": {"verified_metrics": []}}))


def test_the_slots_saved_brief_reads_the_inputs_back():
    from datetime import date

    from gtm.modules.content_plan import slots
    from gtm.modules.content_sequences.models import ContentRunRecord as Run

    saved = SlotBrief(topic="A case study", case_study=CaseStudyInputs(**CASE)).model_dump()
    back = slots.brief_of(Run(sequence_id=None, channel_key="case studies", slot_state="to_plan", period_start=date(2026, 12, 8), brief=saved))
    assert back.case_study is not None and back.case_study.customer_context.startswith("A mid-size") and len(back.case_study.verified_metrics) == 2
