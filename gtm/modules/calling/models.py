"""Settings > Calling, each rep's Aircall user and number, and the calls the CRM started through Aircall (spec 54)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class CallingSettingsRecord(Base):
    """One row. The Aircall credentials are sealed, entered in Settings only, and never read back out."""

    __tablename__ = "calling_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tools_on: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    rules: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    default_tool: Mapped[str] = mapped_column(String(16))
    override_allowed: Mapped[bool] = mapped_column(Boolean, default=True)
    aircall_sealed: Mapped[str | None] = mapped_column(Text)
    aircall_connected_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class CallingRepRecord(Base):
    """A rep's Aircall user and the number they call from, and the tool they'd rather use for a country."""

    __tablename__ = "calling_reps"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    aircall_user_id: Mapped[int | None] = mapped_column(Integer)
    aircall_user_email: Mapped[str | None] = mapped_column(String(320))
    aircall_number_id: Mapped[int | None] = mapped_column(Integer)
    aircall_number: Mapped[str | None] = mapped_column(String(40))
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class CallingDialRecord(Base):
    """A call the CRM started through Aircall: Aircall's reports of it fold into one activity, the rep's own log when there is one."""

    __tablename__ = "calling_dials"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"))
    digits: Mapped[str] = mapped_column(String(40))
    aircall_user_id: Mapped[int | None] = mapped_column(Integer)
    aircall_call_id: Mapped[str | None] = mapped_column(String(40))
    # activities is the classic app's table; the foreign key is in migration 263.
    activity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    started_at: Mapped[datetime] = mapped_column(DateTime)
