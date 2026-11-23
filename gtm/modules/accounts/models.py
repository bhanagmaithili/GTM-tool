"""Typed models for the account tables. Only the columns this module uses are mapped."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class AccountRecord(Base):
    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String)
    domain: Mapped[str] = mapped_column(String)
    additional_domains: Mapped[list[str] | None] = mapped_column(JSONB)
    # Other names signals call it by, confirmed by a person (the re-match tool's --links): matched like its name (watchtower/accounts_match.py).
    alternative_names: Mapped[list[str] | None] = mapped_column(JSONB)

    industry: Mapped[str | None] = mapped_column(String)
    vertical: Mapped[str | None] = mapped_column(String)
    employee_count: Mapped[int | None] = mapped_column(Integer)
    region: Mapped[str | None] = mapped_column(String)
    headquarters: Mapped[str | None] = mapped_column(String)
    funding_stage: Mapped[str | None] = mapped_column(String)
    ownership_stage: Mapped[str | None] = mapped_column(String)
    description: Mapped[str | None] = mapped_column(Text)
    tech_stack: Mapped[Any] = mapped_column(JSONB)
    has_dap: Mapped[bool] = mapped_column(default=False)
    arr_estimate: Mapped[Decimal | None] = mapped_column(Numeric)

    account_thesis: Mapped[str | None] = mapped_column(Text)
    why_now: Mapped[str | None] = mapped_column(Text)
    beacon_angle: Mapped[str | None] = mapped_column(Text)
    outbound_summary: Mapped[str | None] = mapped_column(Text)
    rep_feedback: Mapped[str | None] = mapped_column(Text)
    pe_investors: Mapped[str | None] = mapped_column(Text)
    vc_investors: Mapped[str | None] = mapped_column(Text)
    strategic_investors: Mapped[str | None] = mapped_column(Text)

    icp_score: Mapped[int | None] = mapped_column(Integer)
    icp_tier: Mapped[str | None] = mapped_column(String)
    account_status: Mapped[str | None] = mapped_column(String)
    account_status_reason: Mapped[str | None] = mapped_column(Text)
    disposition: Mapped[str | None] = mapped_column(String)
    recommended_outreach_lane: Mapped[str | None] = mapped_column(String)
    priority_tag: Mapped[str | None] = mapped_column(String)
    use_case: Mapped[list[str]] = mapped_column(JSONB, default=list)
    events: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)

    assigned_to_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    # Legacy copies of the owner's name and email, kept in sync by the legacy
    # app; read here only so search matches what the legacy list matches.
    assigned_rep: Mapped[str | None] = mapped_column(String)
    assigned_rep_email: Mapped[str | None] = mapped_column(String)
    sdr_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    # When the current AE or SDR was set to someone new (migration 913; a trigger keeps it, whichever code assigns). NULL: owned before it was recorded.
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime)
    lead_origin: Mapped[str | None] = mapped_column(String)
    marketing_channel: Mapped[str | None] = mapped_column(String)
    marketing_attribution: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # first touch's campaign / asset / UTM fields (migration 521)
    # Set when an event-tag import moved the account into Marketing Inbound.
    marketing_moved_at: Mapped[datetime | None] = mapped_column(DateTime)
    # A shared account (a regular account that got a Marketing Inbound prospect, migration 153) keeps the AE and
    # SDR above and has its own marketing AE and SDR; the classic assignment endpoints write them (origin=marketing).
    marketing_shared_at: Mapped[datetime | None] = mapped_column(DateTime)
    marketing_ae_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    marketing_sdr_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    enrichment_sources: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # The research's output and the import's verdicts: queried by the list's
    # facets and the brief, never loaded with the row.
    enrichment_cache: Mapped[dict[str, Any] | None] = mapped_column(JSONB, deferred=True)
    intent_signals: Mapped[dict[str, Any] | None] = mapped_column(JSONB, deferred=True)
    enriched_at: Mapped[datetime | None] = mapped_column(DateTime)
    sourcing_batch_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sourcing_batches.id"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_by_name: Mapped[str | None] = mapped_column(String)

    deleted_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Prospecting (spec section 20): when its people were last looked for, and how that went.
    prospected_at: Mapped[datetime | None] = mapped_column(DateTime)
    prospect_state: Mapped[str | None] = mapped_column(String)
    prospect_missing_roles: Mapped[list[str] | None] = mapped_column(JSONB)
    prospect_notes: Mapped[str | None] = mapped_column(Text)
    prospect_error: Mapped[str | None] = mapped_column(Text)
    # Spec 51: the account's own ICP verdict, and whether it still needs one (accounts/icp.py). NULL predates 51.
    icp_check: Mapped[str | None] = mapped_column(String(12))
    icp_verdict: Mapped[str | None] = mapped_column(String(16))
    icp_motion: Mapped[str | None] = mapped_column(String(8))
    icp_verdict_tier: Mapped[str | None] = mapped_column(String(4))
    icp_reason: Mapped[str | None] = mapped_column(Text)
    icp_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    icp_checked_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # The Sales side's motion (M1, M2 or M4); the partner side's is on company_workspace (accounts/motion.py). motion_set_by_id is
    # null while a machine set it, and the person once someone did: a person's value is never overwritten by a machine.
    motion: Mapped[str | None] = mapped_column(String(8))
    motion_set_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    motion_set_at: Mapped[datetime | None] = mapped_column(DateTime)
    # The ABM tier (G-04): tier_1, tier_2 or tier_3; None means not on the hunt list. Set by marketing (marketing_abm), read-only elsewhere.
    abm_tier: Mapped[str | None] = mapped_column(String(8))
    abm_approved_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    abm_approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    abm_excluded_reason: Mapped[str | None] = mapped_column(Text)
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
    version: Mapped[int] = mapped_column(Integer, default=1)


class AccountStatusChange(Base):
    __tablename__ = "account_status_history"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    from_status: Mapped[str | None] = mapped_column(String)
    to_status: Mapped[str | None] = mapped_column(String)
    changed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    changed_at: Mapped[datetime] = mapped_column(DateTime)
    reason: Mapped[str | None] = mapped_column(Text)


class AccountMotionChange(Base):
    """One change of an account's motion in one workspace; no person means a machine (accounts/motion.py)."""

    __tablename__ = "account_motion_history"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    workspace: Mapped[str] = mapped_column(String(16))
    from_motion: Mapped[str | None] = mapped_column(String(8))
    to_motion: Mapped[str | None] = mapped_column(String(8))
    changed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    changed_at: Mapped[datetime] = mapped_column(DateTime)
    reason: Mapped[str | None] = mapped_column(Text)


class SourcingBatch(Base):
    """Every account belongs to a batch (enforced by a trigger from migration 059)."""

    __tablename__ = "sourcing_batches"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    filename: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String)
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    processed_rows: Mapped[int] = mapped_column(Integer, default=0)
    created_companies: Mapped[int] = mapped_column(Integer, default=0)
    skipped_rows: Mapped[int] = mapped_column(Integer, default=0)
    failed_rows: Mapped[int] = mapped_column(Integer, default=0)
    meta: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_by_name: Mapped[str | None] = mapped_column(String)
    created_by_email: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class CompanyWorkspaceRecord(Base):
    """A company's own row in a workspace other than Sales (spec 46.4): its partner owners, status and tags.

    Sales keeps its values on ``companies`` as before. A company is still one record per domain; this row is what
    Partnerships knows about it, so each side has its own owners and deals.
    """

    __tablename__ = "company_workspace"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    workspace: Mapped[str] = mapped_column(String(16))
    ae_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    sdr_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime)  # when the partner AE or SDR was last set to someone new (migration 913)
    status: Mapped[str | None] = mapped_column(String(32))
    status_reason: Mapped[str | None] = mapped_column(Text)
    tier: Mapped[str | None] = mapped_column(String(32))
    motion: Mapped[str | None] = mapped_column(String(32))
    partner_types: Mapped[list[str]] = mapped_column(JSONB, default=list)
    source: Mapped[str | None] = mapped_column(String(64))
    platforms: Mapped[list[str]] = mapped_column(JSONB, default=list)
    practice: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    intent_level: Mapped[str | None] = mapped_column(String(16))
    intent_updated_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
