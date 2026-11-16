"""Intent tracking's tables. What each check decides lives in Studio; the CRM keeps the results."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts.models import AccountRecord  # noqa: F401  (the foreign keys below resolve through it)
from gtm.modules.deals.models import DealRecord  # noqa: F401
from gtm.modules.prospects.models import ProspectRecord  # noqa: F401
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioRunRecord  # noqa: F401
from gtm.platform.db import Base


class IntentWatchRecord(Base):
    """One watched company, by domain. ``deal_id`` or ``sourcing_account_id`` is the record it's watched through."""

    __tablename__ = "intent_watch"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    domain: Mapped[str] = mapped_column(String, unique=True)
    company_name: Mapped[str] = mapped_column(String, default="")
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    deal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("deals.id", ondelete="SET NULL"))
    sourcing_account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sourcing_accounts.id", ondelete="SET NULL"))
    segment: Mapped[str] = mapped_column(String(16))
    # sales or partner: which Studio intent workflow checks it (partner only while partner_intent_enabled).
    workspace: Mapped[str] = mapped_column(String(8), default="sales", server_default="sales")
    # The deal stage or sourcing status behind the segment: when it changes, the company entered somewhere new.
    stage: Mapped[str | None] = mapped_column(String)
    # Set when something says to check it soon. Cleared by the check.
    trigger_reason: Mapped[str | None] = mapped_column(String)
    triggered_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_score: Mapped[int | None] = mapped_column(Integer)
    # Checks queued for it that came back without a result. A good one sets it back to 0 (the card's "check failing").
    failed_checks: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_failed_at: Mapped[datetime | None] = mapped_column(DateTime)
    queued_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("studio_run_log.id", ondelete="SET NULL"))
    sweep_state: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    last_swept_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class IntentSignalRecord(Base):
    """One thing seen about a company: found by a check, or by the free sweep and passed to the next check."""

    __tablename__ = "intent_signal"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # None for a signal not tied to a company yet: it waits in ``triage``.
    domain: Mapped[str | None] = mapped_column(String)
    deal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("deals.id", ondelete="SET NULL"))
    sourcing_account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sourcing_accounts.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(32), default="intent_agent")
    polarity: Mapped[str] = mapped_column(String(8), default="positive")
    type: Mapped[str | None] = mapped_column(String)
    detail: Mapped[str | None] = mapped_column(Text)
    date: Mapped[str | None] = mapped_column(String)
    source_url: Mapped[str | None] = mapped_column(Text)
    strength: Mapped[str | None] = mapped_column(String(8))
    is_trigger: Mapped[bool] = mapped_column(Boolean, default=False)
    execution_id: Mapped[str | None] = mapped_column(String)
    # Who and what a Sales Navigator or Signado signal is about, as it arrived and as it matched.
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"))
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    ae_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    signal_key: Mapped[str | None] = mapped_column(String)
    person: Mapped[str | None] = mapped_column(String)
    person_url: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(String)
    headline: Mapped[str | None] = mapped_column(Text)
    company_name: Mapped[str | None] = mapped_column(String)
    company_url: Mapped[str | None] = mapped_column(Text)
    salesnav_type: Mapped[str | None] = mapped_column(String)
    kind: Mapped[str | None] = mapped_column(String)
    monitor: Mapped[str | None] = mapped_column(String)
    time_text: Mapped[str | None] = mapped_column(String)
    captured_at: Mapped[datetime | None] = mapped_column(DateTime)
    # unmatched or candidate: not tied to a watched company, so it waits for a person. dismissed: they said no.
    triage: Mapped[str | None] = mapped_column(String(12))
    # What a source says beyond the columns: Signado's AI score, why they fit, location, and who wrote the post.
    extra: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # A person followed up on a marketing signal (a newsletter reply, say): when, and who.
    acted_on_at: Mapped[datetime | None] = mapped_column(DateTime)
    acted_on_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class IntentScoreRecord(Base):
    """A company's score at one check. (domain, checked_at) is the spec's idempotency key, so a result applies once."""

    __tablename__ = "intent_score_history"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    domain: Mapped[str] = mapped_column(String)
    score: Mapped[int | None] = mapped_column(Integer)
    trend: Mapped[str | None] = mapped_column(String)
    checked_at: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class IntentAlertRecord(Base):
    """A high-intent trigger, open until someone deals with it."""

    __tablename__ = "intent_alerts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    idempotency_key: Mapped[str] = mapped_column(String, unique=True)
    domain: Mapped[str] = mapped_column(String)
    deal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("deals.id", ondelete="SET NULL"))
    sourcing_account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sourcing_accounts.id", ondelete="SET NULL"))
    kind: Mapped[str | None] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(Text, default="")
    notify: Mapped[str | None] = mapped_column(String(16))
    intent_score: Mapped[int | None] = mapped_column(Integer)
    trend: Mapped[str | None] = mapped_column(String)
    # Stored while silent mode was on, so nobody was told. It isn't sent later (spec 31.3).
    silent: Mapped[bool] = mapped_column(Boolean, default=False)
    triggers: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(8), default="open")
    snoozed_until: Mapped[date | None] = mapped_column(Date)
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolved_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
