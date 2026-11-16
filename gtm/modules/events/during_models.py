"""Tables for the day of the event (Events P5): the event lead's sidecar, expected guests, debrief suggestions, brief drafts, one switch row."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.deals.models import DealRecord  # noqa: F401  (foreign keys resolve through it)
from gtm.modules.events.models import EventRecord  # noqa: F401
from gtm.modules.intake.models import InboundLeadRecord  # noqa: F401
from gtm.modules.prospects.models import ProspectRecord  # noqa: F401
from gtm.platform.db import Base


class EventLeadDetailRecord(Base):
    """1:1 with an inbound lead captured at an event. The lead stays the one record Marketing counts; this says what the booth learned."""

    __tablename__ = "event_lead_details"

    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inbound_leads.id", ondelete="CASCADE"), primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), index=True)
    rating: Mapped[str | None] = mapped_column(String(8))  # hot | warm | cold
    captured_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    source: Mapped[str] = mapped_column(String(8), default="phone")  # phone | scan
    next_step: Mapped[str | None] = mapped_column(Text)
    next_step_due: Mapped[date | None] = mapped_column(Date)
    outcome: Mapped[str | None] = mapped_column(String(20))  # demo_scheduled | cold | no_show | null
    wave: Mapped[int] = mapped_column(Integer, default=1)
    attended: Mapped[bool | None] = mapped_column(Boolean)
    deal_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("deals.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(Text)
    day: Mapped[date | None] = mapped_column(Date)
    workspace: Mapped[str] = mapped_column(String, default="sales")
    # How the lead ended (a word from the admin-editable list in the events settings, e.g. "converted to deal"). Null while the lead is open. Each change is also a line in the lead's history.
    end_status: Mapped[str | None] = mapped_column(String(60))
    end_status_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_status_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class EventGuestRecord(Base):
    __tablename__ = "event_guests"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"))
    prospect_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("contacts.id", ondelete="SET NULL"))
    person: Mapped[str] = mapped_column(String(240))
    host_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    day: Mapped[date | None] = mapped_column(Date)
    gift: Mapped[str | None] = mapped_column(String(200))
    gift_item_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # the premium gift in P4's inventory, when it exists
    gift_given: Mapped[bool] = mapped_column(Boolean, default=False)
    attended: Mapped[bool | None] = mapped_column(Boolean)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("inbound_leads.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    workspace: Mapped[str] = mapped_column(String, default="sales")


class EventDuringSettingsRecord(Base):
    """One row. Every switch ships OFF."""

    __tablename__ = "event_during_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    owner_routing_on: Mapped[bool] = mapped_column(Boolean, default=False)  # event leads go to the account's owner (else the event's owner), never the rotation
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EventDebriefSuggestionRecord(Base):
    """What the debrief agent proposes for a lead. Only a person applies it."""

    __tablename__ = "event_debrief_suggestions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("inbound_leads.id", ondelete="CASCADE"), index=True)
    day: Mapped[date | None] = mapped_column(Date)
    proposed: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(12), default="proposed")  # proposed | applied | dismissed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    workspace: Mapped[str] = mapped_column(String, default="sales")


class EventBriefDraftRecord(Base):
    """A traveller's brief pack as a draft document. Nothing sends it."""

    __tablename__ = "event_brief_drafts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    traveller_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    traveller_name: Mapped[str | None] = mapped_column(String)
    title: Mapped[str | None] = mapped_column(String(300))
    sections: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(12), default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    workspace: Mapped[str] = mapped_column(String, default="sales")
