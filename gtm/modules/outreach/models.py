"""One step of one person's campaign: the words, and whether a rep has approved them (spec 21.5).

The foreign keys are in the database (migration 192), and left out here so this model needs nothing else loaded.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class OutreachDraftRecord(Base):
    __tablename__ = "outreach_draft"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    enrollment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    account_company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # None for a signal touch, which sits outside the schedule.
    step_index: Mapped[int | None] = mapped_column(Integer)
    channel: Mapped[str] = mapped_column(String(20))
    # new | reply, for an email.
    thread: Mapped[str | None] = mapped_column(String(8))
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    ps_line: Mapped[str | None] = mapped_column(Text)
    generated_body: Mapped[str | None] = mapped_column(Text)
    generated_at: Mapped[datetime | None] = mapped_column(DateTime)
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    edit_distance: Mapped[int | None] = mapped_column(Integer)
    inputs: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(12), default="draft")
    hold_reason: Mapped[str | None] = mapped_column(Text)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    send_via: Mapped[str | None] = mapped_column(String(16))
    outreach_inbox_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    gmail_message_id: Mapped[str | None] = mapped_column(String(998))
    gmail_thread_id: Mapped[str | None] = mapped_column(String(255))
    heyreach_ref: Mapped[str | None] = mapped_column(String(255))
    error: Mapped[str | None] = mapped_column(Text)
    # The Studio run writing it now, so it isn't asked for twice.
    drafting_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    needs_refresh: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_with_signal: Mapped[bool] = mapped_column(Boolean, default=False)
    signal_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
