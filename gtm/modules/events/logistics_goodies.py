"""The standing goodies inventory, what each event takes from it, and the Studio helper that suggests quantities (OFF)."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events.logistics_models import EventGoodiesAllocRecord, GoodiesInventoryRecord
from gtm.modules.events.logistics_schemas import Allocation, AllocationChange, AllocationCreate, GoodiesSuggestion, InventoryChange, InventoryCreate, InventoryItem
from gtm.modules.events.logistics_service import apply, event_of, row_of
from gtm.modules.events.models import EventRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform import workspace
from gtm.platform.errors import Conflict, NotFound

SLOT = "events.goodies_qty"
_inv, _alloc = GoodiesInventoryRecord, EventGoodiesAllocRecord


def item_view(row: GoodiesInventoryRecord, allocated: int = 0) -> InventoryItem:
    return InventoryItem(id=row.id, item=row.item, kind=row.kind, quantity=row.quantity, location=row.location, condition=row.condition, reusable=row.reusable, amount=row.unit_amount, currency=row.currency, note=row.note, allocated_to_upcoming=allocated)


async def _stock(session: AsyncSession, item_id: uuid.UUID) -> GoodiesInventoryRecord:
    row = await session.get(_inv, item_id)
    if row is None or row.workspace != workspace.current(session):
        raise NotFound("That inventory item doesn't exist.")
    return row


async def upcoming_allocated(session: AsyncSession, today: date) -> dict[uuid.UUID, int]:
    """Per item, how many are allocated to events that haven't ended (an event with no date counts as upcoming). An event whose Goodies are Not Applicable takes none."""
    ends = func.coalesce(EventRecord.date_end, EventRecord.date_start)
    rows = (await session.execute(
        select(_alloc.item_id, func.sum(_alloc.qty)).join(EventRecord, EventRecord.id == _alloc.event_id)
        .where(_alloc.workspace == workspace.current(session), (ends >= today) | ends.is_(None), ~EventRecord.logistics_not_applicable.contains(["goodies"])).group_by(_alloc.item_id)
    )).all()  # fmt: skip
    return {item: int(total) for item, total in rows}


async def inventory(session: AsyncSession, today: date) -> list[InventoryItem]:
    rows = (await session.scalars(select(_inv).where(_inv.workspace == workspace.current(session)).order_by(_inv.kind, _inv.item))).all()
    used = await upcoming_allocated(session, today)
    return [item_view(row, used.get(row.id, 0)) for row in rows]


async def add_item(session: AsyncSession, body: InventoryCreate, now: datetime) -> GoodiesInventoryRecord:
    data = body.model_dump()
    data["unit_amount"] = data.pop("amount")
    data.pop("vat_included")
    row = GoodiesInventoryRecord(id=uuid.uuid4(), workspace=workspace.current(session), updated_at=now, **data)
    session.add(row)
    await session.flush()
    return row


async def change_item(session: AsyncSession, item_id: uuid.UUID, body: InventoryChange, now: datetime) -> None:
    row = await _stock(session, item_id)
    apply(row, body, now=now, only=("item", "kind", "quantity", "location", "condition", "reusable", "currency", "note"))
    if "amount" in body.model_fields_set:
        row.unit_amount = body.amount


async def remove_item(session: AsyncSession, item_id: uuid.UUID) -> None:
    await session.delete(await _stock(session, item_id))


async def allocations(session: AsyncSession, event_id: uuid.UUID, today: date) -> list[Allocation]:
    rows = (await session.execute(
        select(_alloc, _inv).join(_inv, _inv.id == _alloc.item_id).where(_alloc.event_id == event_id, _alloc.workspace == workspace.current(session)).order_by(_inv.item, _alloc.created_at)
    )).all()  # fmt: skip
    used = await upcoming_allocated(session, today)
    return [
        Allocation(id=a.id, event_id=a.event_id, item_id=a.item_id, item=i.item, qty=a.qty, assigned_guest=a.assigned_guest, given_at=a.given_at, on_hand=i.quantity, shortfall=max(0, used.get(i.id, 0) - i.quantity))
        for a, i in rows
    ]


async def allocate(session: AsyncSession, event_id: uuid.UUID, body: AllocationCreate, now: datetime) -> _alloc:
    await event_of(session, event_id)
    await _stock(session, body.item_id)
    row = EventGoodiesAllocRecord(id=uuid.uuid4(), event_id=event_id, workspace=workspace.current(session), item_id=body.item_id, qty=body.qty, assigned_guest=(body.assigned_guest or "").strip() or None, created_at=now)
    session.add(row)
    await session.flush()
    return row


async def change_allocation(session: AsyncSession, event_id: uuid.UUID, alloc_id: uuid.UUID, body: AllocationChange, now: datetime) -> None:
    row = await row_of(session, _alloc, event_id, alloc_id)
    apply(row, body, only=("qty", "assigned_guest"))
    if body.given is not None:
        row.given_at = now if body.given else None


# ---- Studio: events.goodies_qty (an agent, off until an admin sets it up). It suggests; nothing is allocated for anyone. ----

async def build_payload(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    event = await event_of(session, uuid.UUID(str((run.request or {})["event_id"])))
    stock = (await session.scalars(select(_inv).where(_inv.workspace == workspace.current(session)))).all()
    data = {
        "event_id": str(event.id), "mode": SLOT,
        "event": {"name": event.name, "type": "tradeshow", "city": event.location, "date_start": event.date_start.isoformat() if event.date_start else None},
        # The expected counts come from the event's accounts and booth schedule once those exist; the agent is told when they aren't known.
        "expected": {"guests": None, "booked_meetings": None, "vip": None},
        "inventory": [{"item_id": str(row.id), "item": row.item, "qty_on_hand": row.quantity, "location": row.location} for row in stock],
        "past_events_usage": [],
    }
    return {"data": json.dumps(data), "event_id": str(event.id)}


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """Keep what the agent suggested on the run, once, for a person to read. Nothing is allocated from it."""
    run.status, run.ended_at, run.error = status, now, error
    if output and run.ingested_at is None:
        run.counts = {**(run.counts or {}), "items": list(output.get("items") or []), "premium_gifts": list(output.get("premium_gifts") or []), "partial": partial}
        run.ingested_at = now


async def ask(session: AsyncSession, event_id: uuid.UUID, started_by: uuid.UUID, now: datetime) -> StudioRunRecord:
    await event_of(session, event_id)
    slot = await session.get(StudioJobSlotRecord, SLOT)
    if slot is None or not slot.ready:
        raise Conflict(f"The {SLOT} job is switched off or has no agent set.")
    if await _latest(session, event_id, active_only=True) is not None:
        raise Conflict("A goodies suggestion for this event is already being worked out.")
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=SLOT, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=started_by, queued_at=now, counts={}, skipped=[], request={"event_id": str(event_id)})
    session.add(run)
    await session.flush()
    return run


async def _latest(session: AsyncSession, event_id: uuid.UUID, *, active_only: bool = False) -> StudioRunRecord | None:
    query = select(StudioRunRecord).where(StudioRunRecord.job_slot == SLOT, StudioRunRecord.request["event_id"].as_string() == str(event_id))
    if active_only:
        query = query.where(StudioRunRecord.status.in_(ACTIVE_RUN_STATES))
    return (await session.scalars(query.order_by(StudioRunRecord.queued_at.desc()).limit(1))).first()


async def suggestion(session: AsyncSession, event_id: uuid.UUID) -> GoodiesSuggestion:
    run = await _latest(session, event_id)
    if run is None:
        return GoodiesSuggestion(status="none")
    counts = run.counts or {}
    return GoodiesSuggestion(status=run.status, items=counts.get("items") or [], premium_gifts=counts.get("premium_gifts") or [], error=run.error)
