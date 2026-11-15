"""Events people go to, and which companies take part in them (spec section 16)."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts.models import AccountRecord  # noqa: F401  (the foreign keys below resolve through it)
from gtm.modules.deals.models import DealRecord  # noqa: F401
from gtm.modules.sourcing.models import StudioRunRecord  # noqa: F401
from gtm.platform.db import Base


class EventRecord(Base):
    __tablename__ = "events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String)
    website: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String)
    date_start: Mapped[date | None] = mapped_column(Date)
    date_end: Mapped[date | None] = mapped_column(Date)
    edition_year: Mapped[int | None] = mapped_column(Integer)
    beacon_attending: Mapped[bool] = mapped_column(Boolean, default=False)
    beacon_people: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list)
    notes: Mapped[str | None] = mapped_column(Text)
    last_swept_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("studio_run_log.id", ondelete="SET NULL"))
    # How many days out each pre-event alert has gone (14, 3).
    pre_alerts_sent: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventParticipationRecord(Base):
    __tablename__ = "event_participations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    deal_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("deals.id", ondelete="SET NULL"))
    edition_year: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(20))
    event_date: Mapped[str | None] = mapped_column(String)
    source_url: Mapped[str | None] = mapped_column(Text)
    matched_on: Mapped[str | None] = mapped_column(String)
    matched_text: Mapped[str | None] = mapped_column(Text)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=True)
    rejected: Mapped[bool] = mapped_column(Boolean, default=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # Who the sweep saw take part (P2, all optional: a company-level row has none). The first person is in the columns, everyone in ``people``.
    person_name: Mapped[str | None] = mapped_column(String)
    title: Mapped[str | None] = mapped_column(String)
    persona: Mapped[str | None] = mapped_column(String)
    motion: Mapped[str | None] = mapped_column(String(8))
    people: Mapped[list | None] = mapped_column(JSONB)
