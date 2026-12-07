"""Send to platforms (migration 922): one row per person, per stage, per ad platform. A row is built from a stage the person reached, reviewed by a person, and sent only when a person clicks Send. One row is never sent twice."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class PlatformEventRecord(Base):
    __tablename__ = "platform_events"
    __table_args__ = (UniqueConstraint("lead_id", "platform", "stage", name="uq_platform_events_once"), Index("ix_platform_events_platform_status", "platform", "status"))

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inbound_leads.id", ondelete="CASCADE"))
    platform: Mapped[str] = mapped_column(String(16))  # google_ads, linkedin, reddit, meta, openai
    stage: Mapped[str] = mapped_column(String(16))  # mql, sql, opportunity, closed_won
    event_time: Mapped[datetime] = mapped_column(DateTime)
    value: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    identifier_kind: Mapped[str | None] = mapped_column(String(16))  # click_id or email_hash; none: nothing to match the person with
    identifier: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending, held, sent, failed, skipped
    reason: Mapped[str | None] = mapped_column(Text)
    batch_date: Mapped[date] = mapped_column(Date)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    sent_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
