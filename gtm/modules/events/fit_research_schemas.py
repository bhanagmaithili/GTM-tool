"""The event fit check (F2/F3): what the page reads, and what Studio sends when it suggests an event.

ANSWER SHAPE (the research agent's callback, from the Marketing agent, 16 Nov 16:40 PST; POST /api/v1/studio/results, slot events.fit_research), read tolerantly:
``{event_id, verdict (the research stage's: go|go_small|skip|not_enough_evidence), why, gates{icp_targets, icp_with_persona, icp_adjacent_persona, needs_review, tier1_or_deal: null (the CRM fills it),
expected_meetings, cost_per_meeting|null}, evidence_mix{named_person, designation, company_only, logo_wall_only, audience_profile_only}, confidence: high|medium|low,
companies[{company, domain, role, edition, evidence, logo_wall, titles[], source_url, icp_verdict: M1|M2|review|not_fit|partner_led|unknown, rule, category, persona_match: yes|adjacent|no|unknown, reason, crm{}}],
audience_profile, own_commitment, competitors_present[], themes, gaps[], sources[], issues[], complete}``.
ON RECEIPT the CRM joins its own data to each company by domain, fills ``crm``, sets ``tier1_or_deal`` and computes the FINAL verdict (fit_research.final_verdict).
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime

Verdict = Literal["go", "go_small", "skip", "not_enough_evidence"]


class FitCompany(BaseModel):
    name: str | None = None
    domain: str | None = None
    role: str | None = None
    edition: int | str | None = None
    evidence: str | None = Field(
        default=None, description="named_person, designation, company_only or audience_profile_only."
    )
    titles: list[str] = []
    source_url: str | None = None
    icp_verdict: str | None = Field(
        default=None, description="M1, M2, not_fit, vendor, competitor, competitor_adjacent, partner_led or unknown."
    )
    persona_match: str | None = Field(default=None, description="yes, adjacent, no or unknown.")
    reason: str | None = None
    logo_wall: bool | None = Field(default=None, description="Seen only on a sponsor/partner logo wall, with no person or title.")
    rule: str | None = Field(default=None, description="The ICP rule the research applied.")
    category: str | None = None
    in_crm: bool | None = Field(default=None, description="Joined by the CRM from its own data.")
    crm_status: str | None = Field(default=None, description="customer, active_deal, prospecting or none.")
    crm_account_id: uuid.UUID | None = None
    crm_icp_tier: str | None = None
    crm_abm_tier: str | None = None
    crm_tier1: bool | None = None
    crm_deal_stage: str | None = None
    crm_deal_owner: str | None = None
    crm_owner: str | None = None
    crm_not_a_fit: bool | None = None
    crm_do_not_target: bool | None = None
    crm_do_not_contact: bool | None = None
    crm_recotap_tier: str | None = None
    crm_recotap_score: int | None = None


class FitGate(BaseModel):
    key: str
    label: str
    value: float | None = None
    target: float | None = Field(default=None, description="What Go needs (the threshold, or the cost limit).")
    small_target: float | None = Field(default=None, description="What Go small needs, where there is one.")
    note: str | None = None


class FitConflict(BaseModel):
    """The research and the CRM disagree about a company."""

    domain: str | None = None
    name: str | None = None
    kind: Literal["target_but_set_aside", "excluded_but_in_play"]
    research: str | None = Field(default=None, description="The research's ICP verdict for the company.")
    crm: str | None = Field(default=None, description="What the CRM says, in words.")


class FitSource(BaseModel):
    url: str
    title: str | None = None


class FitResearch(BaseModel):
    event_id: uuid.UUID
    exists: bool = False
    usable: bool = True  # False: the stored answer has no companies and no reason (a run that did not really happen)
    running: bool = False
    run_status: str | None = None
    run_error: str | None = None
    slot_ready: bool = False
    verdict: Verdict | None = Field(default=None, description="The FINAL verdict, computed by the CRM from the thresholds.")
    research_verdict: Verdict | None = Field(default=None, description="What the research agent said before the CRM joined its own data.")
    why: str | None = None
    gates: list[FitGate] = []
    counts: dict[str, int] = Field(default_factory=dict, description="icp_targets, icp_adjacent_persona and needs_review, as the research counted them.")
    thresholds: dict[str, int] = Field(default_factory=dict, description="The numbers the verdict was computed with: fit_go_icp, fit_go_tier1, fit_small_icp, fit_small_tier1.")
    tier1_list_loaded: bool = True
    conflicts: list[FitConflict] = []
    competitors_present: list[str] = []
    themes: list[str] = []
    gaps: list[str] = []
    issues: list[str] = []
    evidence_mix: dict[str, int] = {}
    confidence: str | None = None
    complete: bool = True
    audience_profile: str | None = None
    own_commitment: str | None = Field(
        default=None, description="What Beacon itself is doing at the event: a note, never counted as an account."
    )
    companies: list[FitCompany] = []
    sources: list[FitSource] = []
    scored_at: UtcDatetime | None = None
    source: str | None = None


class SuggestedEvent(BaseModel):
    """What Studio posts when its own event suggestions find an event: the event and, with it, the fit result."""

    source_ref: str | None = Field(
        default=None,
        max_length=200,
        description="Studio's own id for the suggestion, to keep a repeat from making a second event.",
    )
    name: str = Field(min_length=1, max_length=200)
    website: str | None = Field(default=None, max_length=1000)
    organiser: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    date_start: date | None = None
    date_end: date | None = None
    expected_cost_cents: int | None = Field(default=None, ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    notes: str | None = Field(default=None, max_length=5000)
    fit: dict[str, Any] = Field(default_factory=dict, description="The research agent's answer (see the module note).")


class SuggestedEventResult(BaseModel):
    event_id: uuid.UUID
    created: bool
    fit_stored: bool
