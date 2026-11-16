"""Outside-tool numbers (migration 620): one row per value entered or pulled in, with its source and the day it is true for. History is kept; the latest as_of wins."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Index, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class MetricValueRecord(Base):
    __tablename__ = "mp_metric_value"
    __table_args__ = (Index("ix_mp_metric_value_key_as_of", "metric_key", "as_of"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    metric_key: Mapped[str] = mapped_column(String(80))
    motion_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("mp_motion.id", ondelete="CASCADE"))
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("mp_channel.id", ondelete="CASCADE"))
    value: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    unit: Mapped[str | None] = mapped_column(String(20))
    as_of: Mapped[datetime] = mapped_column(DateTime)
    source: Mapped[str] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    entered_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))  # null = a Studio run or the System
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
