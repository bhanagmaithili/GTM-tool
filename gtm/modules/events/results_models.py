"""Event results: the goals set for an event, the history of edits to them, and the last-edition review the events.review agent drafted.

Every row carries a ``workspace`` (default Sales). A goal row is one per event; an unset goal is null, never zero.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.events.models import EventRecord  # noqa: F401  (the foreign keys below resolve through it)
from gtm.modules.sourcing.models import StudioRunRecord  # noqa: F401
from gtm.platform.db import Base


class EventGoalRecord(Base):
    __tablename__ = "event_goals"
    __table_args__ = (UniqueConstraint("event_id", "workspace", name="uq_event_goals_event"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    meetings: Mapped[int | None] = mapped_column(Integer)
    demos: Mapped[int | None] = mapped_column(Integer)
    pipeline_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    pipeline_currency: Mapped[str | None] = mapped_column(String(3))  # any three letters; never converted
    cost_target: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    cost_currency: Mapped[str | None] = mapped_column(String(3))
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventGoalHistoryRecord(Base):
    """Append-only: one row for every edit of an event's goals."""

    __tablename__ = "event_goal_history"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    text: Mapped[str] = mapped_column(Text)
    by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventReviewRecord(Base):
    """What events.review said about the earlier edition, kept for the next edition's people to read. Only stored: nothing changes because of it."""

    __tablename__ = "event_reviews"
    __table_args__ = (UniqueConstraint("event_id", "workspace", name="uq_event_reviews_event"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))  # the event whose Results page asked
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    reviewed_event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id", ondelete="SET NULL"))  # the earlier edition that was reviewed
    summary: Mapped[str | None] = mapped_column(Text)
    vs_goal: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    what_worked: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    what_didnt: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    recommendation: Mapped[str | None] = mapped_column(String(16))
    reasons: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    next_year_notes: Mapped[str | None] = mapped_column(Text)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("studio_run_log.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
