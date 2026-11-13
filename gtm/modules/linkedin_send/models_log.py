"""The Watchtower intake log (Rakesh, 12 Nov 2026): what Watchtower posted and what the CRM made of each row, kept 15 days live, then archived. Debugging only: no message text or previews, ever."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, Integer, LargeBinary, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class LinkedInIntakeLogRecord(Base):
    """One row of one POST from a rep's Watchtower, with the verdict the CRM gave it."""

    __tablename__ = "linkedin_intake_log"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    received_at: Mapped[datetime] = mapped_column(DateTime)
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    client_version: Mapped[str | None] = mapped_column(String(32))
    endpoint: Mapped[str] = mapped_column(String(24))  # sweep_sent, connections, monitor, observed, profile_pairs, diag, events, health, verify_ack
    list_kind: Mapped[str | None] = mapped_column(String(16))  # invite, connected, conversation, ...
    request_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))  # one per POST
    row_index: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    verdict: Mapped[str] = mapped_column(String(16))  # matched, dropped, suggested, duplicate, ignored
    verdict_detail: Mapped[str | None] = mapped_column(String(60))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class LinkedInIntakeArchiveRecord(Base):
    """A rep's log rows older than 15 days, as one gzipped CSV. Kept in Postgres because the app has no object storage."""

    __tablename__ = "linkedin_intake_archive"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rep_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    row_count: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime)
