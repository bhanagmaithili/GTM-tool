from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.orm.attributes import set_committed_value

from gtm.platform.db import Base


class DealRecord(Base):
    """An opportunity (the legacy ``deals`` table); only the columns this module uses."""

    __tablename__ = "deals"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id"))
    name: Mapped[str] = mapped_column(String)
    pipeline_type: Mapped[str] = mapped_column(String, default="deal")
    # Sales or Partnerships (spec 46.4). A new deal takes the workspace it's made in (gtm.platform.workspace).
    workspace: Mapped[str] = mapped_column(String(16))
    # A sales deal a partner brought in or helped with (spec 46.4), set by partner users; sales sees "Partner: <name>".
    source_partner_company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    partner_role: Mapped[str | None] = mapped_column(String(16))
    stage: Mapped[str] = mapped_column(String)
    value: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    currency_code: Mapped[str | None] = mapped_column(String(3), default="USD")
    # What counts toward the AE's quota when it isn't the deal value (a multi-year contract), and whether the CEO
    # sourced the deal (the AE keeps the credit) or closed it himself (no quota credit).
    first_year_acv: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    founder_role: Mapped[str | None] = mapped_column(String(8))
    close_date_est: Mapped[date | None] = mapped_column(Date)
    close_date: Mapped[date | None] = mapped_column(Date)
    health: Mapped[str | None] = mapped_column(String, default="green")
    health_score: Mapped[int | None] = mapped_column(Integer)
    qualification: Mapped[Any] = mapped_column(JSONB)
    days_in_stage: Mapped[int] = mapped_column(Integer, default=0)
    stage_entered_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime)
    stakeholder_count: Mapped[int] = mapped_column(Integer, default=0)
    priority: Mapped[str] = mapped_column(String, default="normal")
    priority_tag: Mapped[str | None] = mapped_column(String)
    tags: Mapped[Any] = mapped_column(JSONB, default=list)
    use_case: Mapped[Any] = mapped_column(JSONB, default=list)
    description: Mapped[str | None] = mapped_column(Text)
    qualification_reason: Mapped[str | None] = mapped_column(Text)
    next_step: Mapped[str | None] = mapped_column(Text)
    # Someone said this name is right for this account (gtm.modules.deals.name_check).
    name_confirmed: Mapped[str | None] = mapped_column(String)
    next_step_updated_at: Mapped[datetime | None] = mapped_column(DateTime)
    next_step_due_at: Mapped[datetime | None] = mapped_column(DateTime)
    assigned_to_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    sdr_id: Mapped[uuid.UUID | None]
    geography: Mapped[str | None] = mapped_column(String)
    source: Mapped[str | None] = mapped_column(String)
    is_marketing_lead: Mapped[bool] = mapped_column(Boolean, default=False)
    marketing_source: Mapped[str | None] = mapped_column(String)
    marketing_attribution: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # copied from the account at creation (migration 521)
    commit_to_deal: Mapped[bool] = mapped_column(Boolean, default=False)
    meeting_booked_with: Mapped[str | None] = mapped_column(String)
    meeting_booked_from: Mapped[str | None] = mapped_column(String)
    email_cc_alias: Mapped[str | None] = mapped_column(String)
    separate_label: Mapped[str | None] = mapped_column(String(40))  # what makes it a separate deal at an account with another open one; None = the account's deal
    external_source: Mapped[str | None] = mapped_column(String)
    # When the company may be researched again (gtm.modules.sourcing.known).
    do_not_target: Mapped[bool] = mapped_column(Boolean, default=False)
    do_not_target_reason: Mapped[str | None] = mapped_column(Text)
    revisit_date: Mapped[date | None] = mapped_column(Date)
    # Whether intent tracking watches it: "no" until someone changes it, "until" stops after watch_until (stage_notes.py).
    keep_watching: Mapped[str] = mapped_column(String(8), default="yes")
    watch_until: Mapped[date | None] = mapped_column(Date)
    # From intent tracking (gtm.modules.intent).
    high_intent: Mapped[bool] = mapped_column(Boolean, default=False)
    high_intent_payload: Mapped[Any] = mapped_column(JSONB)
    intent_score: Mapped[int | None] = mapped_column(Integer)
    intent_trend: Mapped[str | None] = mapped_column(String)
    motion_fit: Mapped[str | None] = mapped_column(String(8))
    mql_qualified_at: Mapped[datetime | None] = mapped_column(DateTime)
    mql_reason: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class DealContactRecord(Base):
    """A stakeholder on a deal (``deal_contacts``)."""

    __tablename__ = "deal_contacts"

    deal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deals.id"), primary_key=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id"), primary_key=True)
    role: Mapped[str | None] = mapped_column(String)
    added_at: Mapped[datetime | None] = mapped_column(DateTime)
    added_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class StageHistoryRecord(Base):
    """One stage move, written by the legacy move paths (``deal_stage_history``)."""

    __tablename__ = "deal_stage_history"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    deal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deals.id"))
    from_stage: Mapped[str | None] = mapped_column(String)
    to_stage: Mapped[str] = mapped_column(String)
    changed_by_id: Mapped[uuid.UUID | None]
    changed_at: Mapped[datetime] = mapped_column(DateTime)
    reason: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String)


@event.listens_for(DealRecord, "load")
def _qualification_as_object(deal: DealRecord, _context: object) -> None:
    """An array qualification (the old MEDDPICC read's writer, until 5 Nov) loads as one object, so every reader and the next
    save see the deal as it was. It's written back as an object only when the deal is next saved: nothing here writes."""
    if isinstance(deal.qualification, list):
        from gtm.modules.deals.meddpicc import as_object

        set_committed_value(deal, "qualification", as_object(deal.qualification))

