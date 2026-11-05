"""What the research queues read: each row, and one account's full evidence."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.modules.sourcing.vocabulary import Motion, Section
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

QueueSort = Literal["default", "icp_fit", "intent", "revenue", "funding", "last_round", "company", "newest"]


class ReturnTag(BaseModel):
    """An account that came back (sourcing/returning.py): being re-qualified, or its verdict and why, as the lists show it."""

    status: str = Field(description="queued or checking while it's re-qualified; decided or failed after.")
    verdict: str | None = None
    reason: str | None = None
    why: str = Field(description="older_review, snooze_woke, unignored or review_date_passed")
    approved: bool = Field(default=False, description="Qualified: Target, or Needs review Annie approved. It has an intent watch.")


class QueueRow(BaseModel):
    requalify: ReturnTag | None = None
    revenue_disagrees: bool = False
    duplicate_owner: str | None = None
    duplicate_status: str | None = None
    id: uuid.UUID
    section: Section
    motion: Motion
    domain: str
    company_name: str
    company_id: uuid.UUID | None
    status: str
    verdict: str | None
    tier: str | None
    icp_fit: int | None
    intent: int | None
    confidence: str | None
    lead_package: str | None
    source_id: str | None
    source_label: str | None = None
    channel: str | None
    exa_fallback: bool
    possible_duplicate: bool
    duplicate_of_id: uuid.UUID | None
    duplicate_of_name: str | None
    is_test: bool
    returning: bool
    run_id: str | None
    routing_notes: list[dict[str, Any]]
    hq: str | None
    region: str | None
    category: str | None
    core_sor: str | None
    fit_type: str | None
    money_band: str | None
    money_bar_met: bool | None
    revenue_best_usd: float | None
    revenue_best_value: str | None
    revenue_best_source: str | None
    revenue_source_count: int
    ownership: str | None
    owner_or_investors: str | None
    funding_total_usd: float | None
    last_round_type: str | None
    last_round_date: date | None
    employees_best: str | None
    ps_team: str | None
    impl_cycle_max_months: float | None
    negative_signal_types: list[str]
    negative_signal_count: int
    has_ps_hiring: bool
    route: str | None
    reason: str | None
    icp_why: str | None
    intent_why: str | None
    source_url: str | None
    personas: list[str]
    open_roles: int | None
    round: int | None
    review_round: int
    has_full_evidence: bool = Field(description="False for a result from before Studio carried full evidence: it can be re-researched.")
    comments: int = Field(0, description="How many comments people wrote on it. A research request from the button isn't one.")
    created_at: UtcDatetime


class QueuePage(BaseModel):
    items: list[QueueRow]
    total: int
    limit: int
    offset: int


class ReviewComment(BaseModel):
    id: uuid.UUID
    type: Literal["text", "voice"]
    purpose: Literal["comment", "note"]
    text: str | None
    author: PersonRef | None
    round: int
    has_audio: bool
    transcript_status: Literal["none", "pending", "done", "failed"]
    transcript_error: str | None
    created_at: UtcDatetime


class GateDelivery(BaseModel):
    """A decision on its way to Studio."""

    event: str
    answer: str
    status: Literal["pending", "sent", "failed", "skipped"]
    attempts: int
    last_error: str | None
    created_at: UtcDatetime
    sent_at: UtcDatetime | None


class SourcedAccountDetail(QueueRow):
    research: dict[str, Any]
    research_history: list[dict[str, Any]]
    past_context: dict[str, Any] | None
    review_after: date | None
    ignore_reason: str | None
    review_loop_state: Literal["none", "pending", "started", "failed"]
    review_loop_error: str | None
    thread: list[ReviewComment]
    deliveries: list[GateDelivery]


class FacetOption(BaseModel):
    value: str
    label: str


class QueueFacets(BaseModel):
    verdicts: list[str]
    tiers: list[str]
    fit_types: list[str]
    confidences: list[str]
    money_bands: list[str]
    ownerships: list[str]
    regions: list[str]
    categories: list[str]
    negative_types: list[str]
    sources: list[FacetOption]
    rounds: list[int]
    available: list[str] = Field(description="The filters with fixed choices that have a row to find: icp_fit, intent, revenue, funding, last_round, cycle, ps_hiring, past_context, test.")
