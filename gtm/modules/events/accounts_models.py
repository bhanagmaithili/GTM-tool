"""The pre-event account tables (P2): who is invited or expected, what we scored, the sequences started from the event, and the booth schedule.

Every table carries a ``workspace`` (default 'sales') so Partnerships can use the same flow later; no partner screens exist yet.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts.models import AccountRecord  # noqa: F401  (foreign keys resolve through it)
from gtm.modules.events.models import EventRecord  # noqa: F401
from gtm.modules.sequences.models import SequenceRecord  # noqa: F401
from gtm.modules.sourcing.models import StudioRunRecord  # noqa: F401
from gtm.platform.db import Base


def _fk(table: str, *, ondelete: str, null: bool = True) -> Mapped:
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=null)


class EventImportRecord(Base):
    """One committed list import. A dry run writes nothing, so only a commit leaves a row."""

    __tablename__ = "event_imports"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = _fk("events", ondelete="CASCADE", null=False)
    workspace: Mapped[str] = mapped_column(String(16), server_default="sales")
    filename: Mapped[str | None] = mapped_column(String)
    rows: Mapped[int] = mapped_column(Integer, default=0)
    matched: Mapped[int] = mapped_column(Integer, default=0)
    unmatched: Mapped[int] = mapped_column(Integer, default=0)
    added: Mapped[int] = mapped_column(Integer, default=0)
    already_there: Mapped[int] = mapped_column(Integer, default=0)
    created_by_id: Mapped[uuid.UUID | None] = _fk("users", ondelete="SET NULL")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventAccountRecord(Base):
    """A company on an event's list. ``account_id`` is empty until the row is matched to an existing account: nothing here ever creates an account."""

    __tablename__ = "event_accounts"
    __table_args__ = (
        Index("uq_event_accounts_account", "event_id", "account_id", "workspace", unique=True, postgresql_where=text("account_id IS NOT NULL")),
        Index("ix_event_accounts_event", "event_id"),
        Index("ix_event_accounts_review", "event_id", "review_state"),
    )  # fmt: skip

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = _fk("events", ondelete="CASCADE", null=False)
    workspace: Mapped[str] = mapped_column(String(16), server_default="sales")
    account_id: Mapped[uuid.UUID | None] = _fk("companies", ondelete="SET NULL")
    raw_name: Mapped[str | None] = mapped_column(String)
    raw_domain: Mapped[str | None] = mapped_column(String)
    match_kind: Mapped[str] = mapped_column(String(12), server_default="none")
    # For a near match: the account a person might pick. Never applied by itself.
    suggested_account_id: Mapped[uuid.UUID | None] = _fk("companies", ondelete="SET NULL")
    source: Mapped[str] = mapped_column(String(16), server_default="import")
    # False: a company we think should be there but isn't (the "not attending but should" group).
    attending: Mapped[bool] = mapped_column(Boolean, server_default="true")
    role: Mapped[str | None] = mapped_column(String(20))
    import_id: Mapped[uuid.UUID | None] = _fk("event_imports", ondelete="SET NULL")
    # What events.not_attending_rank said about a company that isn't going (empty for the rest).
    rank_score: Mapped[int | None] = mapped_column(Integer)
    rank_reason: Mapped[str | None] = mapped_column(Text)
    offer_ticket: Mapped[bool] = mapped_column(Boolean, server_default="false")
    owner_ae_id: Mapped[uuid.UUID | None] = _fk("users", ondelete="SET NULL")
    owner_sdr_id: Mapped[uuid.UUID | None] = _fk("users", ondelete="SET NULL")
    created_by_id: Mapped[uuid.UUID | None] = _fk("users", ondelete="SET NULL")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # Review: imported rows wait as 'pending' until an approver adds ('approved') or ignores them. Every reader of the list reads approved rows only.
    review_state: Mapped[str] = mapped_column(String(12), server_default="approved")
    review_comment: Mapped[str | None] = mapped_column(Text)
    # Why a company the fit research found is on the list (F6): evidence label, titles, source link, ICP verdict, persona match, role, edition. Empty for every other row.
    research: Mapped[dict | None] = mapped_column(JSONB)
    reviewed_by_id: Mapped[uuid.UUID | None] = _fk("users", ondelete="SET NULL")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)


class EventAccountReviewRecord(Base):
    """Every review decision on a row (pending, approved, ignored, re-opened). Appended, never edited."""

    __tablename__ = "event_account_reviews"
    __table_args__ = (Index("ix_event_account_reviews_row", "row_id", "at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    row_id: Mapped[uuid.UUID] = _fk("event_accounts", ondelete="CASCADE", null=False)
    event_id: Mapped[uuid.UUID] = _fk("events", ondelete="CASCADE", null=False)
    workspace: Mapped[str] = mapped_column(String(16), server_default="sales")
    state: Mapped[str] = mapped_column(String(12))
    comment: Mapped[str | None] = mapped_column(Text)
    by_id: Mapped[uuid.UUID | None] = _fk("users", ondelete="SET NULL")
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventSequenceRecord(Base):
    """A sequence started from the event page for one group. Every step of it still waits for the rep's approval."""

    __tablename__ = "event_sequences"
    __table_args__ = (UniqueConstraint("event_id", "group_key", "sequence_id", "workspace", name="uq_event_sequences"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = _fk("events", ondelete="CASCADE", null=False)
    workspace: Mapped[str] = mapped_column(String(16), server_default="sales")
    group_key: Mapped[str] = mapped_column(String(32))
    sequence_id: Mapped[uuid.UUID] = _fk("sequences", ondelete="CASCADE", null=False)
    people_enrolled: Mapped[int] = mapped_column(Integer, server_default="0")
    people_left_out: Mapped[int] = mapped_column(Integer, server_default="0")
    started_by_id: Mapped[uuid.UUID | None] = _fk("users", ondelete="SET NULL")
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventBoothSlotRecord(Base):
    """A time at the booth with a named host. A slot with no meeting is open; one with a meeting waits to be confirmed."""

    __tablename__ = "event_booth_slots"
    __table_args__ = (Index("ix_event_booth_slots_event", "event_id", "starts_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = _fk("events", ondelete="CASCADE", null=False)
    workspace: Mapped[str] = mapped_column(String(16), server_default="sales")
    starts_at: Mapped[datetime] = mapped_column(DateTime)
    ends_at: Mapped[datetime] = mapped_column(DateTime)
    host_user_id: Mapped[uuid.UUID | None] = _fk("users", ondelete="SET NULL")
    # meetings has no ORM model, so its foreign key (ON DELETE SET NULL) lives in the migration only.
    meeting_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    account_id: Mapped[uuid.UUID | None] = _fk("companies", ondelete="SET NULL")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[uuid.UUID | None] = _fk("users", ondelete="SET NULL")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventFitRecord(Base):
    """What events.fit_score said about an event's participants. Kept apart from ``events`` so that table stays P1's."""

    __tablename__ = "event_fit"
    __table_args__ = (UniqueConstraint("event_id", "workspace", name="uq_event_fit_event"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = _fk("events", ondelete="CASCADE", null=False)
    workspace: Mapped[str] = mapped_column(String(16), server_default="sales")
    summary: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    accounts: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    recommendation: Mapped[str | None] = mapped_column(Text)
    scored_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    run_id: Mapped[uuid.UUID | None] = _fk("studio_run_log", ondelete="SET NULL")


class EventDncRecord(Base):
    """The do-not-contact list uploaded with an event's account import (E47-2): a domain or an email nobody starts a sequence for from this event."""

    __tablename__ = "event_dnc"
    __table_args__ = (UniqueConstraint("event_id", "workspace", "value", name="uq_event_dnc_value"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = _fk("events", ondelete="CASCADE", null=False)
    workspace: Mapped[str] = mapped_column(String(16), server_default="sales")
    kind: Mapped[str] = mapped_column(String(8))  # domain | email
    value: Mapped[str] = mapped_column(String(320))  # lower case
    filename: Mapped[str | None] = mapped_column(String)
    created_by_id: Mapped[uuid.UUID | None] = _fk("users", ondelete="SET NULL")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
