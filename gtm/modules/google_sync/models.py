"""The Google sync's one settings row and its run log (migration 722). The service account key is sealed (gtm.platform.secrets) and never returned."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Float, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base

DEFAULT_SITE = "sc-domain:beacon.li"
DEFAULT_PROPERTY = "485816560"
SITE_HOST = "beacon.li"


class GoogleSyncSettings(Base):
    __tablename__ = "marketing_google_sync"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    gsc_site: Mapped[str] = mapped_column(String(200), default=DEFAULT_SITE, server_default=DEFAULT_SITE)
    ga4_property: Mapped[str] = mapped_column(String(40), default=DEFAULT_PROPERTY, server_default=DEFAULT_PROPERTY)
    calculator_event: Mapped[str | None] = mapped_column(
        String(100)
    )  # the GA4 event name for a finished ROI calculator (A9-3)
    service_account_key: Mapped[str | None] = mapped_column(Text)  # sealed; never returned by any endpoint
    service_account_email: Mapped[str | None] = mapped_column(String(300))
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_week_start: Mapped[date | None] = mapped_column(Date)
    last_status: Mapped[str | None] = mapped_column(String(20))
    last_error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GoogleSyncRun(Base):
    __tablename__ = "marketing_google_sync_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    week_start: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(20))  # weekly | backfill | manual
    status: Mapped[str] = mapped_column(String(20))  # ok | failed | skipped
    counts: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SearchQueryRow(Base):
    """One query that showed one page in one synced week (migration 888): the top rows by impressions, replaced when the week is read again."""

    __tablename__ = "marketing_search_queries"
    __table_args__ = (UniqueConstraint("week_start", "page_key", "query", name="uq_marketing_search_queries"), Index("ix_marketing_search_queries_week_impr", "week_start", "impressions"))

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    week_start: Mapped[date] = mapped_column(Date)
    page_key: Mapped[str] = mapped_column(String(500))
    query: Mapped[str] = mapped_column(String(500))
    clicks: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    impressions: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    ctr: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    position: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
