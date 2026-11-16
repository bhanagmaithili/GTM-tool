"""One readiness report per event per day, kept so people can see how the gaps moved (E46-4)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class EventReadinessReportRecord(Base):
    __tablename__ = "event_readiness_reports"
    __table_args__ = (UniqueConstraint("event_id", "day", name="uq_event_readiness_day"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date)
    ready: Mapped[bool] = mapped_column(Boolean, default=False)
    days_to_go: Mapped[int] = mapped_column()
    gaps: Mapped[list] = mapped_column(JSONB, default=list)  # [{key, label, detail}]
    workspace: Mapped[str] = mapped_column(String, server_default="sales", default="sales")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
