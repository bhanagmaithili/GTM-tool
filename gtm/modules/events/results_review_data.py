"""Two extra figures for the ``events.review`` payload that the Results page itself does not show: the lead funnel and what logistics cost.

Both are read-only sums over rows that already exist. Money stays in its own currency (cents per currency code), never converted or added across currencies.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events.accounts_booth import _meetings
from gtm.modules.events.logistics_models import EventBoothItemRecord, EventGoodiesAllocRecord, EventShipmentRecord, EventTravellerRecord, GoodiesInventoryRecord
from gtm.modules.events.models import EventRecord

TOUCH_WINDOW = timedelta(days=2)
Cents = dict[str, int]


def _cents(value: Any) -> int:
    try:
        return int((Decimal(str(value)) * 100).to_integral_value())
    except (ArithmeticError, ValueError):
        return 0


def _add(pot: dict[str, Cents], group: str, currency: str | None, amount: Any, default: str) -> None:
    if amount in (None, "", 0):
        return
    pot[group][(currency or default or "USD").upper()] += _cents(amount)


async def logistics_cost(session: AsyncSession, event: EventRecord) -> dict[str, Cents]:
    """What the event's logistics cost, per group and per currency, in cents: travel, booth (items marked covered by the package are not counted), goodies (quantity times the unit price), shipping."""
    pot: dict[str, Cents] = defaultdict(lambda: defaultdict(int))
    off = frozenset(event.logistics_not_applicable or ())  # a section marked Not Applicable costs nothing
    for traveller in (await session.scalars(select(EventTravellerRecord).where(EventTravellerRecord.event_id == event.id))).all() if "travel" not in off else []:
        for item in (traveller.items or {}).values():
            if isinstance(item, dict) and item.get("status") != "not_needed":
                _add(pot, "travel", item.get("currency"), item.get("amount"), event.currency)
    for item in (await session.scalars(select(EventBoothItemRecord).where(EventBoothItemRecord.event_id == event.id))).all() if "booth" not in off else []:
        if item.status not in ("covered_by_package", "not_needed"):
            _add(pot, "booth", item.currency, item.amount, event.currency)
    for qty, unit, currency in (await session.execute(
        select(EventGoodiesAllocRecord.qty, GoodiesInventoryRecord.unit_amount, GoodiesInventoryRecord.currency).join(GoodiesInventoryRecord, GoodiesInventoryRecord.id == EventGoodiesAllocRecord.item_id).where(EventGoodiesAllocRecord.event_id == event.id)
    )).all() if "goodies" not in off else []:  # fmt: skip
        if unit is not None:
            _add(pot, "goodies", currency, Decimal(str(unit)) * int(qty or 0), event.currency)
    for shipment in (await session.scalars(select(EventShipmentRecord).where(EventShipmentRecord.event_id == event.id))).all() if "shipments" not in off else []:
        if shipment.status == "not_needed":
            continue
        _add(pot, "shipping", shipment.currency, shipment.amount, event.currency)
    return {group: dict(sorted(cents.items())) for group, cents in pot.items() if cents}


async def funnel(session: AsyncSession, leads: list[Any]) -> dict[str, int]:
    """Captured leads and how far each got. Touched in 2 days: a demo was set up, the lead was ended, or its company had a meeting (not cancelled, not internal) made or booked within two days of the capture. Untouched is the rest."""
    m = _meetings
    by_account: dict[uuid.UUID, list[Any]] = defaultdict(list)
    accounts = {r.account_id for r in leads if r.account_id}
    if accounts:
        for row in (await session.execute(select(m.c.company_id, m.c.created_at, m.c.scheduled_at).where(m.c.company_id.in_(accounts), m.c.status.is_distinct_from("cancelled"), m.c.is_internal.is_distinct_from(True)))).all():
            by_account[row.company_id].append(row)

    def touched(row: Any) -> bool:
        if row.outcome == "demo_scheduled" or row.end_status:
            return True
        if not row.captured_at or not row.account_id:
            return False
        start = row.captured_at.replace(tzinfo=None)
        return any(any(t is not None and start <= t <= start + TOUCH_WINDOW for t in (x.created_at, x.scheduled_at)) for x in by_account.get(row.account_id, []))

    n = sum(1 for r in leads if touched(r))
    return {"captured": len(leads), "touched_in_2_days": n, "demo_scheduled": sum(1 for r in leads if r.outcome == "demo_scheduled"), "cold": sum(1 for r in leads if r.outcome == "cold"),
            "no_show": sum(1 for r in leads if r.outcome == "no_show"), "untouched": len(leads) - n}  # fmt: skip
