from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class EnrichmentSettingsRecord(Base):
    """One row: the provider order for each contact field."""

    __tablename__ = "enrichment_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    provider_order: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # MoltSets can't serve a phone at or below this many phone tokens left, nor email or LinkedIn past this many records in an hour. Studio then isn't asked for them.
    phone_token_floor: Mapped[int] = mapped_column(Integer, default=10)
    records_per_hour: Mapped[int] = mapped_column(Integer, default=1000)
    # Who hears when a provider fails or MoltSets can't serve a field, besides the sales reviewers.
    alert_emails: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # A Studio phone-token count older than this many hours is treated as unknown (and phone is served); an admin can type the current count until the next Studio report.
    tokens_stale_hours: Mapped[int] = mapped_column(Integer, default=24)
    tokens_override: Mapped[int | None] = mapped_column(Integer)
    tokens_override_at: Mapped[datetime | None] = mapped_column(DateTime)
    tokens_override_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # A field MoltSets said it couldn't serve (a token or rate-limit error on a run), and until when Studio isn't asked for it.
    blocked: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class ProviderCallRecord(Base):
    """One provider call for one field of one person: what Rakesh reads to see spend per provider. Credits are the provider's own unit."""

    __tablename__ = "enrichment_provider_calls"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    at: Mapped[datetime] = mapped_column(DateTime, index=True)
    provider: Mapped[str] = mapped_column(String(24))
    field: Mapped[str] = mapped_column(String(24))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    outcome: Mapped[str] = mapped_column(String(16))
    credits: Mapped[int] = mapped_column(Integer, default=0)
    estimated: Mapped[bool] = mapped_column(Boolean, default=True)
    reason: Mapped[str | None] = mapped_column(Text)
    triggered_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class PhoneRevealRecord(Base):
    """One request to Apollo for a person's mobile number. The number arrives later, by webhook, so it waits here as ``pending`` until it does, or a few hours pass (``expired``).

    ``received`` and ``none`` are final: a repeat of the same callback does nothing. An ``expired`` one still takes a late number, as long as the person has none.
    """

    __tablename__ = "enrichment_phone_reveals"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    apollo_person_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(10), default="pending")
    requested_at: Mapped[datetime] = mapped_column(DateTime)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    enrichment_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    triggered_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
