"""The event fit check (F2/F3): what the page reads, and what Studio sends when it suggests an event.

PLACEHOLDER ANSWER SHAPE (until the research agent's exact callback JSON is posted; see crm-agent/20261117-events-F2-F3.md). The agent's answer is read tolerantly:
``{verdict: go|go_small|skip, why, gates: {icp_accounts_right_persona, tier1_or_active_deal, expected_meetings, cost_per_expected_meeting, limit} (numbers or {value, target}),
evidence_mix: {named_person, designation, company_only, audience_only}, confidence: high|medium|low,
companies: [{name, domain, role, edition, evidence: named_person|designation|company_only|audience_only, titles[], source_url, icp_verdict, persona_match, crm_status}], sources: [{url, title}]}``.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime

Verdict = Literal["go", "go_small", "skip"]


class FitCompany(BaseModel):
    name: str | None = None
    domain: str | None = None
    role: str | None = None
    edition: int | str | None = None
    evidence: str | None = Field(default=None, description="named_person, designation, company_only or audience_only.")
    titles: list[str] = []
    source_url: str | None = None
    icp_verdict: str | None = None
    persona_match: str | None = None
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
