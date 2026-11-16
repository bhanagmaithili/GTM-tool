"""Spend lines: the plain list of what an event costs, one line each, in the line's own currency (nothing is converted).

Every row carries a ``workspace`` (default Sales). A line may point at one of the event's approval requests; the link is only a pointer and
never changes the request. Removing a line deletes it; ``event_spend_line_history`` keeps one append-only row for every add, change and removal.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.events.models import EventRecord  # noqa: F401  (the foreign keys below resolve through it)
from gtm.platform.db import Base


class EventSpendLineRecord(Base):
    __tablename__ = "event_spend_lines"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    description: Mapped[str] = mapped_column(String(300))
    category: Mapped[str | None] = mapped_column(String(60))  # free text; the screen suggests a few
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))  # any three letters, as entered; never converted
    vendor: Mapped[str | None] = mapped_column(String(160))
    spent_on: Mapped[date | None] = mapped_column(Date)
    approval_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("event_approvals.id", ondelete="SET NULL"))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventSpendLineHistoryRecord(Base):
    """Append-only: one row per add, change or removal. ``line_id`` has no foreign key, so a removed line's history stays."""

    __tablename__ = "event_spend_line_history"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    line_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # added | changed | removed
    text: Mapped[str] = mapped_column(Text)
    by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
