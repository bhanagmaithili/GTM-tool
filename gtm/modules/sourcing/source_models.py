"""One row per source the research runs read, and the place it has got to (source-state spec v1, 10 Nov). The CRM is the only writer of the state."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base

CHANNELS = ("g2_gartner", "lookalike", "tech_list", "marketplace", "hiring", "conference", "feed", "tracxn", "page_list", "yc")
MOTIONS = ("M1", "M2", "M3", "M4")
STATUSES = ("ok", "thin", "error", "blocked")


class SourcingSourceRecord(Base):
    __tablename__ = "sourcing_sources"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source_id: Mapped[str] = mapped_column(String(80), unique=True)
    channel: Mapped[str] = mapped_column(String(24))
    motion: Mapped[str] = mapped_column(String(4))
    name: Mapped[str] = mapped_column(String(200), default="")
    url_or_query: Mapped[str] = mapped_column(String(500))
    geo: Mapped[str | None] = mapped_column(String(80))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    priority: Mapped[int] = mapped_column(Integer, default=100)
    total_pages: Mapped[int | None] = mapped_column(Integer)
    next_page: Mapped[int] = mapped_column(Integer, default=1)
    last_mined_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_new_count: Mapped[int] = mapped_column(Integer, default=0)
    last_seen_count: Mapped[int] = mapped_column(Integer, default=0)
    empty_streak: Mapped[int] = mapped_column(Integer, default=0)
    exhausted: Mapped[bool] = mapped_column(Boolean, default=False)
    exhausted_until: Mapped[date | None] = mapped_column(Date)
    # Mine, beyond the spec: for the view, a later per-source alert, and applying a run's result once.
    last_status: Mapped[str | None] = mapped_column(String(10))
    last_error: Mapped[str | None] = mapped_column(Text)
    error_streak: Mapped[int] = mapped_column(Integer, default=0)
    last_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
