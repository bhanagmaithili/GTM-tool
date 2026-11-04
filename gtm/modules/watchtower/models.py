"""Watchtower's tables: who each AE's extension saves, each AE's switches, and each sync."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts.models import AccountRecord  # noqa: F401  (the foreign keys below resolve through it)
from gtm.modules.deals.models import DealRecord  # noqa: F401
from gtm.modules.prospects.models import ProspectRecord  # noqa: F401
from gtm.platform.db import Base


class SalesNavQueueRecord(Base):
    """One person an AE's extension should save to their Sales Navigator list."""

    __tablename__ = "salesnav_watch_queue"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    ae_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="CASCADE"))
    account_company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    deal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("deals.id", ondelete="SET NULL"))
    segment: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String, default="")
    company: Mapped[str] = mapped_column(String, default="")
    linkedin_url: Mapped[str] = mapped_column(Text)
    salesnav_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime)
    detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SalesNavPersonRecord(Base):
    """One AE's switches. Saves stay off until someone has looked at their calibration."""

    __tablename__ = "salesnav_people"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    saves_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Their own daily limit. Empty uses the org default (spec 14.3).
    save_cap: Mapped[int | None] = mapped_column(Integer)
    calibration: Mapped[Any] = mapped_column(JSONB)
    calibration_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_client: Mapped[str | None] = mapped_column(String)
    # When their Watchtower first reported a Sales Navigator page. Until then their sync is off (spec 48.7).
    salesnav_seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SalesNavRunRecord(Base):
    """One sync from one AE's extension."""

    __tablename__ = "salesnav_runs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    ae_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    run_id: Mapped[str] = mapped_column(String)
    client: Mapped[str | None] = mapped_column(String)
    alerts_read: Mapped[int] = mapped_column(Integer, default=0)
    signals_stored: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    unmatched: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SignadoDeliveryRecord(Base):
    """One Signado webhook call as it arrived, kept 90 days so a mapping fix can run it again. A refused one keeps its headers and size, never its body."""

    __tablename__ = "signado_delivery"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    received_at: Mapped[datetime] = mapped_column(DateTime)
    event: Mapped[str | None] = mapped_column(String(40))
    verified: Mapped[str] = mapped_column(String(16))
    headers: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    body: Mapped[Any] = mapped_column(JSONB)
    body_text: Mapped[str | None] = mapped_column(Text)
    size: Mapped[int] = mapped_column(Integer, default=0)
    leads: Mapped[int] = mapped_column(Integer, default=0)
    stored: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    needs_mapping: Mapped[int] = mapped_column(Integer, default=0)
    candidates: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
