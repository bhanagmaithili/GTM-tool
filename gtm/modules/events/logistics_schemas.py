"""What the event logistics screens send and read."""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

ItemStatus = Literal["pending", "done", "not_needed"]
BoothStatus = Literal["have", "covered_by_package", "to_buy", "to_ship", "not_needed"]  # not_needed is shown as "Not Applicable"
Location = Literal["sf_office", "india_office"]
Kind = Literal["brochure", "kit", "swag", "premium", "uniform", "other"]
Condition = Literal["new", "good", "worn", "damaged"]
ShipmentStatus = Literal["planned", "booked", "in_transit", "delivered", "returned", "not_needed"]
PromotionType = Literal["post", "ad", "email", "landing", "tag", "signature"]
PromotionStatus = Literal["planned", "in_progress", "done", "not_needed"]
Region = Literal["california", "central_us", "east_coast", "london", "other"]
Group = Literal["Structure", "Furniture", "Power and screens", "Engagement", "Small items", "Organiser services"]


def _currency(value: str | None) -> str | None:
    value = (value or "").strip().upper() or None
    if value is not None and not (len(value) == 3 and value.isalpha()):
        raise ValueError("A currency is three letters, such as GBP, USD or INR.")
    return value


class Money(BaseModel):
    """An amount with its own currency, and whether VAT is in it. Never a payment link, bank detail or invoice number."""

    amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    currency: str | None = None
    vat_included: bool | None = Field(default=None, description="Whether VAT is in the amount; empty when not known.")

    _check_currency = field_validator("currency")(_currency)


class TravelItemChange(Money):
    status: ItemStatus | None = None
    note: str | None = Field(default=None, max_length=1000)


class TravelItem(Money):
    key: str
    label: str
    status: ItemStatus
    note: str | None = None
    suggestion: str | None = Field(default=None, description="For local transport: a car or public transport, from the region. A suggestion only.")


class TravellerCreate(BaseModel):
    user_id: uuid.UUID
    international: bool = False
    region: Region | None = None
    due_date: date | None = Field(default=None, description="When the trip's arrangements should be done by.")


class TravellerChange(BaseModel):
    international: bool | None = None
    region: Region | None = None
    due_date: date | None = None
    items: dict[str, TravelItemChange] = Field(default_factory=dict, description="Only the items that change, by key.")


class Traveller(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    user: PersonRef
    international: bool
    region: Region | None = None
    due_date: date | None = None
    items: list[TravelItem]


class BoothItemCreate(Money):
    group: Group
    name: str = Field(min_length=1, max_length=200)
    status: BoothStatus | None = None
    qty: int = Field(default=1, ge=0, le=10000)
    supplier: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=1000)
    owner_id: uuid.UUID | None = Field(default=None, description="Who gets this done; an active person.")
    due_date: date | None = None


class BoothItemChange(BaseModel):
    """Money fields are changed through ``amount``, ``currency`` and ``vat_included`` directly; leave one out to keep it."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    status: BoothStatus | None = None
    qty: int | None = Field(default=None, ge=0, le=10000)
    amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    currency: str | None = None
    vat_included: bool | None = None
    supplier: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=1000)
    owner_id: uuid.UUID | None = None
    due_date: date | None = None

    _check_currency = field_validator("currency")(_currency)


class BoothItem(Money):
    id: uuid.UUID
    group: str
    key: str | None = None
    name: str
    status: BoothStatus | None = None
    qty: int
    supplier: str | None = None
    note: str | None = None
    owner: PersonRef | None = None
    due_date: date | None = None


class InventoryCreate(Money):
    item: str = Field(min_length=1, max_length=200)
    kind: Kind = "swag"
    quantity: int = Field(default=0, ge=0, le=1000000)
    location: Location
    condition: Condition = "good"
    reusable: bool = True
    note: str | None = Field(default=None, max_length=1000)


class InventoryChange(BaseModel):
    item: str | None = Field(default=None, min_length=1, max_length=200)
    kind: Kind | None = None
    quantity: int | None = Field(default=None, ge=0, le=1000000)
    location: Location | None = None
    condition: Condition | None = None
    reusable: bool | None = None
    amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    currency: str | None = None
    note: str | None = Field(default=None, max_length=1000)

    _check_currency = field_validator("currency")(_currency)


class InventoryItem(BaseModel):
    id: uuid.UUID
    item: str
    kind: str
    quantity: int
    location: str
    condition: str
    reusable: bool
    amount: Decimal | None = Field(default=None, description="Cost of one.")
    currency: str | None = None
    note: str | None = None
    allocated_to_upcoming: int = Field(default=0, description="How many are allocated across events that haven't happened yet.")


class AllocationCreate(BaseModel):
    item_id: uuid.UUID
    qty: int = Field(default=1, ge=1, le=100000)
    assigned_guest: str | None = Field(default=None, max_length=200, description="For a premium gift: the guest it is for.")


class AllocationChange(BaseModel):
    qty: int | None = Field(default=None, ge=1, le=100000)
    assigned_guest: str | None = Field(default=None, max_length=200)
    given: bool | None = Field(default=None, description="True ticks it off as given now; false takes the tick back.")


class Allocation(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    item_id: uuid.UUID
    item: str
    qty: int
    assigned_guest: str | None = None
    given_at: UtcDatetime | None = None
    on_hand: int
    shortfall: int = Field(description="How many more this item needs than the inventory holds, counting every upcoming event.")


class ShipmentCreate(Money):
    from_place: str | None = Field(default=None, max_length=200)
    to_place: str | None = Field(default=None, max_length=200)
    carrier: str | None = Field(default=None, max_length=120)
    tracking: str | None = Field(default=None, max_length=120)
    eta: date | None = None
    status: ShipmentStatus = "planned"
    items: str | None = Field(default=None, max_length=2000)
    return_label: bool = False
    owner_id: uuid.UUID | None = Field(default=None, description="Who gets this shipped; an active person.")
    due_date: date | None = Field(default=None, description="When it has to be sent by (the arrival date stays in eta).")


class ShipmentChange(BaseModel):
    from_place: str | None = Field(default=None, max_length=200)
    to_place: str | None = Field(default=None, max_length=200)
    carrier: str | None = Field(default=None, max_length=120)
    tracking: str | None = Field(default=None, max_length=120)
    eta: date | None = None
    status: ShipmentStatus | None = None
    items: str | None = Field(default=None, max_length=2000)
    return_label: bool | None = None
    amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    currency: str | None = None
    vat_included: bool | None = None
    owner_id: uuid.UUID | None = None
    due_date: date | None = None

    _check_currency = field_validator("currency")(_currency)


class Shipment(Money):
    id: uuid.UUID
    event_id: uuid.UUID
    from_place: str | None = None
    to_place: str | None = None
    carrier: str | None = None
    tracking: str | None = None
    eta: date | None = None
    status: str
    items: str | None = None
    return_label: bool
    owner: PersonRef | None = None
    due_date: date | None = None


class PromotionCreate(BaseModel):
    type: PromotionType
    title: str | None = Field(default=None, max_length=200)
    link: str | None = Field(default=None, max_length=2000)
    status: PromotionStatus = "planned"
    owner_id: uuid.UUID | None = None
    due_at: UtcDatetime | None = None


class PromotionChange(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    link: str | None = Field(default=None, max_length=2000)
    status: PromotionStatus | None = None
    owner_id: uuid.UUID | None = None
    due_at: UtcDatetime | None = None


class PromotionPiece(BaseModel):
    """The Review and send piece a promotion item opened, and where it stands (draft, in review, sent back, approved, posted)."""

    id: uuid.UUID
    status: str
    posted_url: str | None = None
    posted_at: UtcDatetime | None = None


class Promotion(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    type: str
    title: str | None = None
    link: str | None = None
    status: str
    owner: PersonRef | None = None
    due_at: UtcDatetime | None = None
    piece: PromotionPiece | None = None


class OnsiteCheckChange(BaseModel):
    status: ItemStatus | None = None
    note: str | None = Field(default=None, max_length=1000)


class OnsiteCheckCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class OnsiteCheck(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    key: str | None = None
    name: str
    status: str
    tested_at: UtcDatetime | None = None
    tested_by: PersonRef | None = None
    note: str | None = None


class LogisticsSummary(BaseModel):
    travel_items_total: int
    travel_items_done: int
    booth_total: int
    booth_decided: int
    booth_covered: int
    goodies_short: int
    shipments_open: int
    promotion_done: int
    promotion_total: int
    onsite_done: int
    onsite_total: int


class SectionChange(BaseModel):
    not_applicable: bool = Field(description="True marks the whole section Not Applicable for this event (its rows are kept); false brings it back.")


class Logistics(BaseModel):
    can_edit: bool
    not_applicable: list[str] = Field(default_factory=list, description="Section ids marked Not Applicable for this event: travel, booth, goodies, shipments, promotion, onsite. They never count as incomplete.")
    event_type: str = Field(default="tradeshow", description="The event's type: a roundtable or webinar has no booth, shipment, goodie or travel work.")
    summary: LogisticsSummary
    travellers: list[Traveller]
    booth: list[BoothItem]
    goodies: list[Allocation]
    shipments: list[Shipment]
    promotions: list[Promotion]
    onsite: list[OnsiteCheck]


class GoodiesSuggestion(BaseModel):
    status: str
    items: list[dict[str, Any]] = []
    premium_gifts: list[dict[str, Any]] = []
    error: str | None = None


class GoodiesAsk(BaseModel):
    run_id: uuid.UUID
