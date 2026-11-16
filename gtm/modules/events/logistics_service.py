"""Event logistics: travellers, booth checklist, shipments, promotion and on-site tests. Nothing here sends or buys anything."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import logistics_tasks as tasks
from gtm.modules.events import logistics_templates as tpl
from gtm.modules.events.logistics_models import (
    EventBoothItemRecord, EventOnsiteCheckRecord, EventPromotionRecord, EventShipmentRecord, EventTravellerRecord,
)
from gtm.modules.events.logistics_schemas import (
    BoothItem, BoothItemChange, BoothItemCreate, OnsiteCheck, OnsiteCheckChange, OnsiteCheckCreate, Promotion, PromotionChange, PromotionCreate, PromotionPiece,
    Shipment, ShipmentChange, ShipmentCreate, TravelItem, Traveller, TravellerChange, TravellerCreate,
)
from gtm.modules.events.models import EventRecord
from gtm.modules.events.vocabulary import BOOTH_TYPES
from gtm.platform import workspace
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

# Columns that can't be empty: a null from the screen leaves them as they were.
_NEVER_EMPTY = frozenset({"status", "qty", "quantity", "kind", "location", "condition", "reusable", "return_label", "international", "name", "item"})


async def event_of(session: AsyncSession, event_id: uuid.UUID) -> EventRecord:
    event = await session.get(EventRecord, event_id)
    if event is None:
        raise NotFound("That event doesn't exist.")
    return event


async def row_of(session: AsyncSession, model: Any, event_id: uuid.UUID, row_id: uuid.UUID) -> Any:
    row = await session.get(model, row_id)
    if row is None or row.event_id != event_id or row.workspace != workspace.current(session):
        raise NotFound("That row doesn't exist on this event.")
    return row


async def names(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(wanted)))).all())


def person(found: dict[uuid.UUID, str], user_id: uuid.UUID | None) -> PersonRef | None:
    return PersonRef(id=user_id, name=found.get(user_id, "Someone")) if user_id else None


def apply(row: Any, body: BaseModel, *, only: tuple[str, ...] | None = None, now: datetime | None = None) -> None:
    """Set the fields the caller sent (a field sent as null is cleared), and stamp ``updated_at``."""
    for key in body.model_fields_set:
        if (only is None or key in only) and not (key in _NEVER_EMPTY and getattr(body, key) is None):
            setattr(row, key, getattr(body, key))
    if now is not None and hasattr(row, "updated_at"):
        row.updated_at = now


# ---- Travel ----

def _travel_items(row: EventTravellerRecord) -> list[TravelItem]:
    saved = row.items or {}
    out = []
    for key, label in tpl.TRAVEL_ITEMS:
        one = saved.get(key) or {}
        suggestion = tpl.TRANSPORT_SUGGESTION.get(row.region or "") if key == "transport" else None
        out.append(TravelItem(key=key, label=label, status=one.get("status", "pending"), note=one.get("note"), amount=one.get("amount"), currency=one.get("currency"), vat_included=one.get("vat_included"), suggestion=suggestion))
    return out


def traveller_view(row: EventTravellerRecord, found: dict[uuid.UUID, str]) -> Traveller:
    return Traveller(id=row.id, event_id=row.event_id, user=person(found, row.user_id), international=row.international, region=row.region, due_date=row.due_date, items=_travel_items(row))  # type: ignore[arg-type]


def _starting_items(international: bool) -> dict[str, Any]:
    # Visa and forex are only for international trips; for a domestic one they start as not needed, and can be changed.
    return {key: {"status": "not_needed"} for key in tpl.INTERNATIONAL_ONLY if not international}


async def add_traveller(session: AsyncSession, event_id: uuid.UUID, body: TravellerCreate, now: datetime) -> EventTravellerRecord:
    await event_of(session, event_id)
    if await session.get(UserRecord, body.user_id) is None:
        raise NotFound("That person doesn't exist.")
    ws = workspace.current(session)
    taken = await session.scalar(select(EventTravellerRecord.id).where(EventTravellerRecord.event_id == event_id, EventTravellerRecord.user_id == body.user_id, EventTravellerRecord.workspace == ws))
    if taken:
        raise Conflict("That person is already on this event's travel list.")
    row = EventTravellerRecord(id=uuid.uuid4(), event_id=event_id, user_id=body.user_id, workspace=ws, international=body.international, region=body.region, due_date=body.due_date, items=_starting_items(body.international), created_at=now, updated_at=now)
    session.add(row)
    await session.flush()
    await tasks.sync(session, await event_of(session, event_id), now)
    return row


async def change_traveller(session: AsyncSession, event_id: uuid.UUID, traveller_id: uuid.UUID, body: TravellerChange, now: datetime) -> None:
    row = await row_of(session, EventTravellerRecord, event_id, traveller_id)
    apply(row, body, only=("international", "region", "due_date"))
    items = dict(row.items or {})
    for key, change in body.items.items():
        if key not in dict(tpl.TRAVEL_ITEMS):
            raise Unprocessable(f"{key} isn't a travel item.")
        merged = {**items.get(key, {}), **{field: (str(value) if field == "amount" and value is not None else value) for field, value in change.model_dump(exclude_unset=True).items()}}
        items[key] = {field: value for field, value in merged.items() if value is not None}
    row.items = items  # a new dict, so the JSON column notices the change
    row.updated_at = now
    await session.flush()
    await tasks.sync(session, await event_of(session, event_id), now)


# ---- Booth ----

def booth_view(row: EventBoothItemRecord, found: dict[uuid.UUID, str] | None = None) -> BoothItem:
    return BoothItem(id=row.id, group=row.group, key=row.key, name=row.name, status=row.status, qty=row.qty, amount=row.amount, currency=row.currency, vat_included=row.vat_included, supplier=row.supplier, note=row.note, owner=person(found or {}, row.owner_id), due_date=row.due_date)


async def generate_booth(session: AsyncSession, event_id: uuid.UUID, now: datetime) -> int:
    """Add every item of the default list the event doesn't have yet. Items covered by the package stay in the list."""
    event = await event_of(session, event_id)
    if event.type not in BOOTH_TYPES:
        return 0  # a roundtable or webinar has no booth
    ws = workspace.current(session)
    have = set((await session.scalars(select(EventBoothItemRecord.key).where(EventBoothItemRecord.event_id == event_id, EventBoothItemRecord.workspace == ws))).all())
    added = 0
    for sort, (group, key, name, qty) in enumerate(tpl.BOOTH_TEMPLATE):
        if key not in have:
            session.add(EventBoothItemRecord(id=uuid.uuid4(), event_id=event_id, workspace=ws, group=group, key=key, name=name, qty=qty, sort=sort, created_at=now, updated_at=now))
            added += 1
    await session.flush()
    return added


async def add_booth_item(session: AsyncSession, event_id: uuid.UUID, body: BoothItemCreate, now: datetime) -> EventBoothItemRecord:
    event = await event_of(session, event_id)
    await check_owner(session, body.owner_id)
    row = EventBoothItemRecord(id=uuid.uuid4(), event_id=event_id, workspace=workspace.current(session), sort=1000, created_at=now, updated_at=now, **body.model_dump())
    session.add(row)
    await session.flush()
    await tasks.sync(session, event, now)
    return row


async def change_booth_item(session: AsyncSession, event_id: uuid.UUID, item_id: uuid.UUID, body: BoothItemChange, now: datetime) -> None:
    event = await event_of(session, event_id)
    row = await row_of(session, EventBoothItemRecord, event_id, item_id)
    await check_owner(session, body.owner_id)
    apply(row, body, now=now)
    await session.flush()
    await tasks.sync(session, event, now)


# ---- Shipments ----

def shipment_view(row: EventShipmentRecord, found: dict[uuid.UUID, str] | None = None) -> Shipment:
    return Shipment(owner=person(found or {}, row.owner_id), due_date=row.due_date, id=row.id, event_id=row.event_id, from_place=row.from_place, to_place=row.to_place, carrier=row.carrier, tracking=row.tracking, eta=row.eta, status=row.status, items=row.items, return_label=row.return_label, amount=row.amount, currency=row.currency, vat_included=row.vat_included)


async def add_shipment(session: AsyncSession, event_id: uuid.UUID, body: ShipmentCreate, now: datetime) -> EventShipmentRecord:
    event = await event_of(session, event_id)
    await check_owner(session, body.owner_id)
    row = EventShipmentRecord(id=uuid.uuid4(), event_id=event_id, workspace=workspace.current(session), created_at=now, updated_at=now, **body.model_dump())
    session.add(row)
    await session.flush()
    await tasks.sync(session, event, now)
    return row


async def change_shipment(session: AsyncSession, event_id: uuid.UUID, shipment_id: uuid.UUID, body: ShipmentChange, now: datetime) -> None:
    event = await event_of(session, event_id)
    row = await row_of(session, EventShipmentRecord, event_id, shipment_id)
    await check_owner(session, body.owner_id)
    apply(row, body, now=now)
    await session.flush()
    await tasks.sync(session, event, now)


# ---- Promotion ----

def promotion_view(row: EventPromotionRecord, found: dict[uuid.UUID, str], pieces: dict[uuid.UUID, PromotionPiece] | None = None) -> Promotion:
    return Promotion(id=row.id, event_id=row.event_id, type=row.type, title=row.title, link=row.link, status=row.status, owner=person(found, row.owner_id), due_at=row.due_at, piece=(pieces or {}).get(row.piece_id) if row.piece_id else None)


async def _check_owner(session: AsyncSession, owner_id: uuid.UUID | None) -> None:
    if owner_id and await session.get(UserRecord, owner_id) is None:
        raise NotFound("That person doesn't exist.")


async def check_owner(session: AsyncSession, owner_id: uuid.UUID | None) -> None:
    """An owner is someone who exists and is active (a person who has left can't be given work)."""
    if owner_id is None:
        return
    owner = await session.get(UserRecord, owner_id)
    if owner is None:
        raise NotFound("That person doesn't exist.")
    if not owner.is_active:
        raise Unprocessable("That person isn't active, so they can't be given this.")


async def add_promotion(session: AsyncSession, event_id: uuid.UUID, body: PromotionCreate, now: datetime) -> EventPromotionRecord:
    await event_of(session, event_id)
    await _check_owner(session, body.owner_id)
    data = body.model_dump()
    data["due_at"] = body.due_at.replace(tzinfo=None) if body.due_at else None
    row = EventPromotionRecord(id=uuid.uuid4(), event_id=event_id, workspace=workspace.current(session), created_at=now, updated_at=now, **data)
    session.add(row)
    await session.flush()
    return row


async def change_promotion(session: AsyncSession, event_id: uuid.UUID, promotion_id: uuid.UUID, body: PromotionChange, now: datetime) -> None:
    row = await row_of(session, EventPromotionRecord, event_id, promotion_id)
    await _check_owner(session, body.owner_id)
    apply(row, body, now=now, only=("title", "link", "status", "owner_id"))
    if "due_at" in body.model_fields_set:
        row.due_at = body.due_at.replace(tzinfo=None) if body.due_at else None


# ---- On-site tests ----

def onsite_view(row: EventOnsiteCheckRecord, found: dict[uuid.UUID, str]) -> OnsiteCheck:
    return OnsiteCheck(id=row.id, event_id=row.event_id, key=row.key, name=row.name, status=row.status, tested_at=row.tested_at, tested_by=person(found, row.tested_by_id), note=row.note)


async def generate_onsite(session: AsyncSession, event_id: uuid.UUID, now: datetime) -> int:
    event = await event_of(session, event_id)
    if event.type not in BOOTH_TYPES:
        return 0  # the on-site booth tests are for a tradeshow
    ws = workspace.current(session)
    have = set((await session.scalars(select(EventOnsiteCheckRecord.key).where(EventOnsiteCheckRecord.event_id == event_id, EventOnsiteCheckRecord.workspace == ws))).all())
    added = 0
    for key, name in tpl.ONSITE_TEMPLATE:
        if key not in have:
            session.add(EventOnsiteCheckRecord(id=uuid.uuid4(), event_id=event_id, workspace=ws, key=key, name=name, created_at=now))
            added += 1
    await session.flush()
    return added


async def add_onsite(session: AsyncSession, event_id: uuid.UUID, body: OnsiteCheckCreate, now: datetime) -> EventOnsiteCheckRecord:
    await event_of(session, event_id)
    row = EventOnsiteCheckRecord(id=uuid.uuid4(), event_id=event_id, workspace=workspace.current(session), name=body.name, created_at=now)
    session.add(row)
    await session.flush()
    return row


async def change_onsite(session: AsyncSession, event_id: uuid.UUID, check_id: uuid.UUID, body: OnsiteCheckChange, actor: uuid.UUID, now: datetime) -> None:
    row = await row_of(session, EventOnsiteCheckRecord, event_id, check_id)
    apply(row, body)
    if "status" in body.model_fields_set:
        row.tested_at, row.tested_by_id = (now, actor) if row.status == "done" else (None, None)
