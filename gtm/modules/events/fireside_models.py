"""Fireside sign-ups: people who filled the event's Framer form, kept against the event (D43-3). Nothing here sends anything."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.events.models import EventRecord  # noqa: F401  (the foreign key below resolves through it)
from gtm.platform.db import Base


class EventSignupRecord(Base):
    __tablename__ = "event_signups"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the inbound lead the form made, when there is one
    form_key: Mapped[str | None] = mapped_column(String(80))
    name: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    company: Mapped[str | None] = mapped_column(String(200))
    title: Mapped[str | None] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
