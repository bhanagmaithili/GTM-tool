"""Event logistics: who travels, the booth checklist, goodies, shipments, promotion and on-site tests (requirement 4.3, 7.1 to 7.4).

Every row carries a ``workspace`` (default Sales) so Partnerships can use it later; pages filter by hand with ``workspace.mine``.
Money is an amount with its own currency (GBP, USD and INR all occur) and a note on whether VAT is in it.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.events.models import EventRecord  # noqa: F401  (the foreign keys below resolve through it)
from gtm.platform.db import Base


def _event_id() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)


class EventTravellerRecord(Base):
    __tablename__ = "event_travellers"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = _event_id()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    international: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # california | central_us | east_coast | london | other: only drives the local-transport suggestion.
    region: Mapped[str | None] = mapped_column(String(20))
    # {item key: {status pending|done|not_needed, note, amount, currency, vat_included}}
    items: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # When the trip's arrangements should be done by. The traveller (user_id) is who the task is for.
    due_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventBoothItemRecord(Base):
    __tablename__ = "event_booth_items"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = _event_id()
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    group: Mapped[str] = mapped_column("item_group", String(24))
    key: Mapped[str | None] = mapped_column(String(48))
    name: Mapped[str] = mapped_column(String(200))
    # None until someone decides: have | covered_by_package | to_buy | to_ship. Covered items are never hidden.
    status: Mapped[str | None] = mapped_column(String(20))
    qty: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    vat_included: Mapped[bool | None] = mapped_column(Boolean)
    supplier: Mapped[str | None] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    due_date: Mapped[date | None] = mapped_column(Date)
    sort: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class GoodiesInventoryRecord(Base):
    """The standing stock, apart from any one event."""

    __tablename__ = "goodies_inventory"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    item: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16), default="swag", server_default="swag")  # brochure|kit|swag|premium|uniform|other
    quantity: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    location: Mapped[str] = mapped_column(String(16))  # sf_office | india_office
    condition: Mapped[str] = mapped_column(String(12), default="good", server_default="good")  # new|good|worn|damaged
    reusable: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    unit_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    note: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventGoodiesAllocRecord(Base):
    """What one event takes from the inventory; a premium gift names the guest it is for."""

    __tablename__ = "event_goodies_alloc"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = _event_id()
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("goodies_inventory.id", ondelete="CASCADE"))
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    qty: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    assigned_guest: Mapped[str | None] = mapped_column(String(200))
    given_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventShipmentRecord(Base):
    __tablename__ = "event_shipments"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = _event_id()
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    from_place: Mapped[str | None] = mapped_column(String(200))
    to_place: Mapped[str | None] = mapped_column(String(200))
    carrier: Mapped[str | None] = mapped_column(String(120))
    tracking: Mapped[str | None] = mapped_column(String(120))
    eta: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12), default="planned", server_default="planned")  # planned|booked|in_transit|delivered|returned
    items: Mapped[str | None] = mapped_column(Text)
    return_label: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    vat_included: Mapped[bool | None] = mapped_column(Boolean)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    due_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventPromotionRecord(Base):
    __tablename__ = "event_promotions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = _event_id()
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    type: Mapped[str] = mapped_column(String(12))  # post|ad|email|landing|tag|signature
    title: Mapped[str | None] = mapped_column(String(200))
    link: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="planned", server_default="planned")  # planned|in_progress|done
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    due_at: Mapped[datetime | None] = mapped_column(DateTime)
    piece_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("content_pieces.id", ondelete="SET NULL"))  # the Review and send piece opened for it (E46-3)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class EventOnsiteCheckRecord(Base):
    """A test of a tool the booth team relies on, done before the doors open."""

    __tablename__ = "event_onsite_checks"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = _event_id()
    workspace: Mapped[str] = mapped_column(String(16), default="sales", server_default="sales")
    key: Mapped[str | None] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="pending", server_default="pending")  # pending|done|not_needed
    tested_at: Mapped[datetime | None] = mapped_column(DateTime)
    tested_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
