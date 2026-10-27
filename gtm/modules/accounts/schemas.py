from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

AccountSort = Literal["recent", "icp_desc", "name_asc", "name_desc", "enriched_first", "unenriched_first", "updated"]


class AccountListItem(BaseModel):
    id: uuid.UUID
    name: str
    domain: str
    domain_unresolved: bool
    industry: str | None
    headquarters: str | None
    employee_count: int | None
    icp_score: int | None
    icp_tier: str | None
    account_status: str | None
    disposition: str | None
    recommended_outreach_lane: str | None
    priority_tag: str | None
    events: list[str]
    lead_origin: str | None
    owner: PersonRef | None
    sdr: PersonRef | None
    prospect_count: int
    enriched_at: UtcDatetime | None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class AccountSummary(BaseModel):
    total: int
    hot: int
    warm: int
    engaged: int
    unresolved_domains: int
    unenriched: int
    prospects: int


class FieldSource(BaseModel):
    """Where a field's current value came from, and when it was set."""

    source: str = Field(description='"manual", "import", or a data provider such as "apollo"')
    at: UtcDatetime | None = None


class AccountDetail(AccountListItem):
    additional_domains: list[str]
    vertical: str | None
    region: str | None
    funding_stage: str | None
    ownership_stage: str | None
    description: str | None
    tech_stack: list[str]
    account_thesis: str | None
    why_now: str | None
    beacon_angle: str | None
    outbound_summary: str | None
    rep_feedback: str | None
    pe_investors: str | None
    vc_investors: str | None
    strategic_investors: str | None
    account_status_reason: str | None
    use_case: list[str]
    marketing_channel: str | None
    created_by_name: str | None
    deal_count: int
    provenance: dict[str, FieldSource]
    version: int


class AccountPatch(BaseModel):
    """Fields the rebuilt record page edits directly.

    Status, owners and domains still go through the legacy endpoints, which
    carry side effects (sequence stops, prospect cascades) not yet ported.
    """

    model_config = ConfigDict(extra="forbid")

    version: int = Field(description="The version the edit was based on; a mismatch answers 409.")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    industry: str | None = None
    vertical: str | None = None
    employee_count: int | None = Field(default=None, ge=0)
    region: str | None = None
    headquarters: str | None = None
    funding_stage: str | None = None
    ownership_stage: str | None = None
    description: str | None = None
    account_thesis: str | None = None
    why_now: str | None = None
    beacon_angle: str | None = None
    outbound_summary: str | None = None
    rep_feedback: str | None = None
    pe_investors: str | None = None
    vc_investors: str | None = None
    strategic_investors: str | None = None
    disposition: str | None = None
    recommended_outreach_lane: str | None = None
    priority_tag: str | None = None
    use_case: list[str] | None = None


class HistoryEntry(BaseModel):
    occurred_at: UtcDatetime
    actor: PersonRef | None
    kind: Literal["created", "changed", "deleted", "status"]
    changes: dict[str, dict[str, object]] = {}
    reason: str | None = None


class Option(BaseModel):
    value: str
    label: str


class AccountOptions(BaseModel):
    statuses: list[Option]
    tiers: list[Option]
    dispositions: list[Option]
    lanes: list[Option]
    events: list[str]
