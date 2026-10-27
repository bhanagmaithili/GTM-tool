"""Typed models for the account tables. Only the columns this module uses are mapped."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base

# The opportunity panel's columns load only when opportunity.py asks for them.
OPPORTUNITY = "opportunity"


class OpportunityColumns:
    """Deal facts and MEDDPICC notes AEs keep on the account itself (the classic Opportunity Details panel)."""

    opp_name: Mapped[str | None] = mapped_column(String, deferred_group=OPPORTUNITY)
    opp_amount: Mapped[Decimal | None] = mapped_column(Numeric, deferred_group=OPPORTUNITY)
    opp_arr: Mapped[Decimal | None] = mapped_column(Numeric, deferred_group=OPPORTUNITY)
    opp_multiyear_license_fee: Mapped[Decimal | None] = mapped_column(Numeric, deferred_group=OPPORTUNITY)
    opp_service_fee: Mapped[Decimal | None] = mapped_column(Numeric, deferred_group=OPPORTUNITY)
    opp_type: Mapped[str | None] = mapped_column(String, deferred_group=OPPORTUNITY)
    opp_sales_category: Mapped[str | None] = mapped_column(String, deferred_group=OPPORTUNITY)
    opp_geolocation: Mapped[str | None] = mapped_column(String, deferred_group=OPPORTUNITY)
    opp_owner: Mapped[str | None] = mapped_column(String, deferred_group=OPPORTUNITY)
    opp_solution_engineer: Mapped[str | None] = mapped_column(String, deferred_group=OPPORTUNITY)
    opp_close_date: Mapped[date | None] = mapped_column(Date, deferred_group=OPPORTUNITY)
    opp_forecast_category: Mapped[str | None] = mapped_column(String, deferred_group=OPPORTUNITY)
    opp_probability: Mapped[float | None] = mapped_column(Float, deferred_group=OPPORTUNITY)
    opp_stage: Mapped[str | None] = mapped_column(String, deferred_group=OPPORTUNITY)
    opp_poc_start_date: Mapped[date | None] = mapped_column(Date, deferred_group=OPPORTUNITY)
    opp_poc_status: Mapped[str | None] = mapped_column(String, deferred_group=OPPORTUNITY)
    opp_aop_doc_link: Mapped[str | None] = mapped_column(String, deferred_group=OPPORTUNITY)
    opp_msp_doc_link: Mapped[str | None] = mapped_column(String, deferred_group=OPPORTUNITY)
    opp_current_deal_status: Mapped[str | None] = mapped_column(Text, deferred_group=OPPORTUNITY)
    medd_business_initiatives: Mapped[str | None] = mapped_column(Text, deferred_group=OPPORTUNITY)
    medd_business_pains: Mapped[str | None] = mapped_column(Text, deferred_group=OPPORTUNITY)
    medd_technical_pains: Mapped[str | None] = mapped_column(Text, deferred_group=OPPORTUNITY)
    medd_size_business_pain: Mapped[float | None] = mapped_column(Float, deferred_group=OPPORTUNITY)
    medd_who_impacted_business: Mapped[str | None] = mapped_column(Text, deferred_group=OPPORTUNITY)
    medd_size_technical_pain: Mapped[float | None] = mapped_column(Float, deferred_group=OPPORTUNITY)
    medd_who_impacted_technical: Mapped[str | None] = mapped_column(Text, deferred_group=OPPORTUNITY)
    medd_metrics: Mapped[str | None] = mapped_column(Text, deferred_group=OPPORTUNITY)
    medd_decision_criteria: Mapped[str | None] = mapped_column(Text, deferred_group=OPPORTUNITY)
    medd_economic_buyer: Mapped[str | None] = mapped_column(String, deferred_group=OPPORTUNITY)
    medd_eb_top_2_priorities: Mapped[str | None] = mapped_column(Text, deferred_group=OPPORTUNITY)
    medd_decision_process: Mapped[str | None] = mapped_column(Text, deferred_group=OPPORTUNITY)
    medd_paper_process: Mapped[str | None] = mapped_column(Text, deferred_group=OPPORTUNITY)
    medd_champion: Mapped[str | None] = mapped_column(String, deferred_group=OPPORTUNITY)
    medd_champion_win: Mapped[str | None] = mapped_column(Text, deferred_group=OPPORTUNITY)
    medd_competition: Mapped[str | None] = mapped_column(Text, deferred_group=OPPORTUNITY)


class AccountRecord(OpportunityColumns, Base):
    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String)
    domain: Mapped[str] = mapped_column(String)
    additional_domains: Mapped[list[str] | None] = mapped_column(JSONB)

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
    lead_origin: Mapped[str | None] = mapped_column(String)
    marketing_channel: Mapped[str | None] = mapped_column(String)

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
