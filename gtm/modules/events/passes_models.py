"""Event passes: a Sales to Marketing hand-off. Sales nominates a person, the approvers say yes in order, and Marketing arranges the ticket."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts.models import AccountRecord  # noqa: F401
from gtm.modules.events.models import EventRecord  # noqa: F401
from gtm.modules.prospects.models import ProspectRecord  # noqa: F401
from gtm.modules.sourcing.models import StudioRunRecord  # noqa: F401
from gtm.platform.db import Base

STATES = ("nominated", "approved_by_head_of_sales", "approved_by_rakesh", "arranged", "confirmed_attending", "declined")


class EventPassRecord(Base):
    __tablename__ = "event_passes"
    __table_args__ = (Index("ix_event_passes_event", "event_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"))
    workspace: Mapped[str] = mapped_column(String(16), server_default="sales")
    company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"))
    prospect_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"))
    person: Mapped[str] = mapped_column(String)
    nominated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    state: Mapped[str] = mapped_column(String(32), server_default="nominated")
    # A sponsored ticket (Rakesh approves, no limit per event) isn't counted against the package's passes.
    sponsored: Mapped[bool] = mapped_column(Boolean, server_default="false")
    task_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventPassHistoryRecord(Base):
    __tablename__ = "event_pass_history"
    __table_args__ = (Index("ix_event_pass_history_pass", "pass_id", "at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pass_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("event_passes.id", ondelete="CASCADE"))
    workspace: Mapped[str] = mapped_column(String(16), server_default="sales")
    state: Mapped[str] = mapped_column(String(32))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    note: Mapped[str | None] = mapped_column(Text)


class EventPassSuggestionRecord(Base):
    """What events.pass_suggestions said. Only stored: nobody is ever nominated from it by itself."""

    __tablename__ = "event_pass_suggestions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"))
    workspace: Mapped[str] = mapped_column(String(16), server_default="sales")
    suggestions: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("studio_run_log.id", ondelete="SET NULL"))
    scored_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
