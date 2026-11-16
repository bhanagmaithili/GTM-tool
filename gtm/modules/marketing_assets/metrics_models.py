"""Asset and author metrics (migration 577): one number per asset or author, week, source and metric, plus the log of every file uploaded. Schemas at the bottom."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base

SOURCES = ("search_console", "linkedin", "manual", "brevo", "g2", "other", "ga4")
# The unique index uq_asset_metrics_key (asset, author, week, source, metric; NULLS NOT DISTINCT) lives in migration 577.


class AssetMetricUpload(Base):
    __tablename__ = "asset_metric_uploads"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(40))
    file_name: Mapped[str] = mapped_column(String(300))
    rows_total: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    matched: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    unmatched: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AssetMetric(Base):
    __tablename__ = "asset_metrics"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    asset_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("marketing_assets.id", ondelete="CASCADE"))
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    week_start: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(40))
    metric: Mapped[str] = mapped_column(Text)
    value: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    upload_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("asset_metric_uploads.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---- schemas -----------------------------------------------------------------------------------------------------------------------------------------

class UnmatchedRow(BaseModel):
    line: int
    url: str | None = None
    reason: str
    kind: str = Field("unmatched", description="'unmatched' (no asset has this address) or 'bad' (the row could not be read).")


class MetricUploadResult(BaseModel):
    id: uuid.UUID | None = Field(None, description="Null for a preview: nothing was stored.")
    source: str
    file_name: str
    rows_total: int
    matched: int
    unmatched: list[UnmatchedRow]
    weeks: list[date]
    metrics_written: int
    preview: bool = False
    created_at: datetime | None = None


class MetricPoint(BaseModel):
    id: uuid.UUID
    week_start: date
    source: str
    metric: str
    value: Decimal
    author_id: uuid.UUID | None = None
    note: str | None = None


class MetricSeries(BaseModel):
    asset_id: uuid.UUID
    points: list[MetricPoint]


class MetricValue(BaseModel):
    metric: str = Field(min_length=1, max_length=60)
    value: Decimal


class MetricWrite(BaseModel):
    week_start: date = Field(description="Any day in the week; stored as that week's Monday.")
    metrics: list[MetricValue] = Field(min_length=1, max_length=40)
    source: str = "manual"
    author_id: uuid.UUID | None = Field(None, description="Credit the numbers to this author on the asset.")
    note: str | None = None


class InboundMessages(BaseModel):
    count: int = Field(ge=1, le=100000)
    note: str | None = None
    week_start: date | None = Field(None, description="Defaults to this week.")


class SummaryMetric(BaseModel):
    source: str
    metric: str
    value: Decimal


class AssetSummary(BaseModel):
    asset_id: uuid.UUID
    asset_key: str
    title: str
    metrics: list[SummaryMetric]


class AuthorSummary(BaseModel):
    author_id: uuid.UUID
    metrics: list[SummaryMetric]


class MetricsSummary(BaseModel):
    weeks: list[date]
    assets: list[AssetSummary]
    authors: list[AuthorSummary]
