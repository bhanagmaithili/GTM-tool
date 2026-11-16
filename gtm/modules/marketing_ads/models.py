"""One uploaded ads export (migration 573). Rows stay in JSONB, one per campaign and day."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class AdExportRecord(Base):
    __tablename__ = "ad_exports"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    platform: Mapped[str] = mapped_column(String(16))  # linkedin | reddit
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    period_from: Mapped[date | None] = mapped_column(Date)
    period_to: Mapped[date | None] = mapped_column(Date)
    file_name: Mapped[str] = mapped_column(String(300))
    rows: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    # Per currency: spend, impressions, clicks, conversions (never summed across currencies), plus the rows that could not be read.
    totals: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    studio_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    review: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(24), default="stored")  # stored | review_queued | reviewed | review_failed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
