"""The goodies shortfall alert: an event close enough whose allocations the inventory can't cover."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.alerts.schemas import Alert
from gtm.modules.events.logistics_goodies import upcoming_allocated
from gtm.modules.events.logistics_models import EventGoodiesAllocRecord, GoodiesInventoryRecord
from gtm.modules.events.models import EventRecord
from gtm.platform import workspace


async def shortfalls(session: AsyncSession, today: date, weeks: int) -> list[tuple[EventRecord, GoodiesInventoryRecord, int, int]]:
    """(event, item, needed across every upcoming event, on hand) for items an event within ``weeks`` weeks takes more of than the stock holds."""
    used = await upcoming_allocated(session, today)
    ws = workspace.current(session)
    rows = (await session.execute(
        select(EventRecord, GoodiesInventoryRecord).join(EventGoodiesAllocRecord, EventGoodiesAllocRecord.event_id == EventRecord.id)
        .join(GoodiesInventoryRecord, GoodiesInventoryRecord.id == EventGoodiesAllocRecord.item_id)
        .where(EventGoodiesAllocRecord.workspace == ws, EventRecord.date_start >= today, EventRecord.date_start <= today + timedelta(weeks=weeks), ~EventRecord.logistics_not_applicable.contains(["goodies"]))
        .group_by(EventRecord.id, GoodiesInventoryRecord.id).having(func.sum(EventGoodiesAllocRecord.qty) > 0).order_by(EventRecord.date_start)
    )).all()  # fmt: skip
    return [(event, item, used.get(item.id, 0), item.quantity) for event, item in rows if used.get(item.id, 0) > item.quantity]


async def goodies_shortfall(run: Any, settings: dict[str, Any]) -> list[Alert]:
    """Tell the people named in the rule, and the event's own people, once per event and item."""
    from gtm.modules.alerts.evaluate import _ids, _to  # the rule runner's own helpers

    found = await shortfalls(run.session, run.now.date(), int(settings["weeks_before"]))
    out = []
    for event, item, needed, on_hand in found:
        who = _to(run, [*_ids(settings["notify"]), event.created_by_id, *(event.beacon_people or [])])
        title = f"Short of {item.item} for {event.name}"
        body = f"The events that haven't happened yet take {needed} of {item.item}, and the {item.location.replace('_', ' ')} stock holds {on_hand}. Top up the inventory (Events page, Setup tab) or lower an allocation on the event's Logistics tab."
        out += [Alert(user, "goodies_shortfall", title, body, f"alert:goodies_shortfall:{event.id}:{item.id}", {"url": f"/events/{event.id}?tab=logistics"}) for user in who]
    return out
