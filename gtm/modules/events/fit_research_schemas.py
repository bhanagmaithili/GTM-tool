"""The event fit check (F2/F3): what the page reads, and what Studio sends when it suggests an event.

ANSWER SHAPE (the research agent's callback, from the Marketing agent, 16 Nov 16:30 PST; POST /api/v1/studio/results, slot events.fit_research), read tolerantly:
``{event_id, verdict: go|go_small|skip|not_enough_evidence, why, gates{icp_with_persona, tier1_or_deal, expected_meetings, cost_per_meeting|null},
evidence_mix{named_person, designation, company_only, audience_profile_only}, confidence: high|medium|low,
companies[{company, domain, role, edition, evidence, titles[], source_url, icp_verdict: M1|M2|not_fit|vendor|competitor_adjacent|partner_led|unknown,
persona_match: yes|adjacent|no|unknown, reason, crm{in_crm, status}}], audience_profile, sources[], complete}``.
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
        default=None, description="M1, M2, not_fit, vendor, competitor_adjacent, partner_led or unknown."
    )
    persona_match: str | None = Field(default=None, description="yes, adjacent, no or unknown.")
    reason: str | None = None
    in_crm: bool | None = Field(default=None, description="From the agent's own CRM check (F1).")
    crm_status: str | None = None


class FitGate(BaseModel):
    key: str
    label: str
    value: float | None = None
    target: float | None = None
    note: str | None = None


class FitSource(BaseModel):
    url: str
    title: str | None = None


class FitResearch(BaseModel):
    event_id: uuid.UUID
    exists: bool = False
    running: bool = False
    run_status: str | None = None
    run_error: str | None = None
    slot_ready: bool = False
    verdict: Verdict | None = None
    why: str | None = None
    gates: list[FitGate] = []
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
