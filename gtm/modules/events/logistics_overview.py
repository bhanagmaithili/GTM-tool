"""Everything an event's logistics tabs show, in one read."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import logistics_goodies as goodies
from gtm.modules.events import logistics_service as s
from gtm.modules.events import logistics_tasks as lt
from gtm.modules.events.promotion_piece import pieces_of
from gtm.modules.events.logistics_models import EventBoothItemRecord, EventOnsiteCheckRecord, EventPromotionRecord, EventShipmentRecord, EventTravellerRecord
from gtm.modules.events.logistics_schemas import Logistics, LogisticsSummary
from gtm.platform import workspace


async def overview(session: AsyncSession, event_id: uuid.UUID, can_edit: bool, now: datetime) -> Logistics:
    event = await s.event_of(session, event_id)
    ws = workspace.current(session)

    async def rows(model, *order):
        return (await session.scalars(select(model).where(model.event_id == event_id, model.workspace == ws).order_by(*order))).all()

    travellers = await rows(EventTravellerRecord, EventTravellerRecord.created_at)
    booth = await rows(EventBoothItemRecord, EventBoothItemRecord.sort, EventBoothItemRecord.name)
    ships = await rows(EventShipmentRecord, EventShipmentRecord.eta.nulls_last(), EventShipmentRecord.created_at)
    promos = await rows(EventPromotionRecord, EventPromotionRecord.due_at.nulls_last(), EventPromotionRecord.created_at)
    checks = await rows(EventOnsiteCheckRecord, EventOnsiteCheckRecord.created_at)
    found = await s.names(session, {t.user_id for t in travellers} | {p.owner_id for p in promos} | {b.owner_id for b in booth} | {x.owner_id for x in ships} | {c.tested_by_id for c in checks})
    piece_by_promo = await pieces_of(session, list(promos))
    views = [s.traveller_view(t, found) for t in travellers]
    gifts = await goodies.allocations(session, event_id, now.date())
    off = frozenset(event.logistics_not_applicable or ())
    # A Not Applicable section counts as nothing to do: no items, nothing open, nothing short. So does an item set to Not Applicable.
    items = [] if "travel" in off else [item for t in views for item in t.items if item.status != "not_needed"]
    live_booth = [] if "booth" in off else [b for b in booth if b.status != "not_needed"]
    live_promos = [] if "promotion" in off else [p for p in promos if p.status != "not_needed"]
    live_checks = [] if "onsite" in off else [c for c in checks if c.status != "not_needed"]
    summary = LogisticsSummary(
        travel_items_total=len(items), travel_items_done=sum(i.status == "done" for i in items),
        booth_total=len(live_booth), booth_decided=sum(b.status is not None for b in live_booth), booth_covered=sum(b.status == "covered_by_package" for b in live_booth),
        goodies_short=0 if "goodies" in off else len({g.item_id for g in gifts if g.shortfall}),
        shipments_open=0 if "shipments" in off else sum(x.status not in lt.SHIPMENT_DONE for x in ships),
        promotion_total=len(live_promos), promotion_done=sum(p.status == "done" for p in live_promos), onsite_total=len(live_checks), onsite_done=sum(c.status == "done" for c in live_checks),
    )
    return Logistics(
        can_edit=can_edit, not_applicable=sorted(off), event_type=event.type, summary=summary, travellers=views, booth=[s.booth_view(b, found) for b in booth], goodies=gifts, shipments=[s.shipment_view(x, found) for x in ships],
        promotions=[s.promotion_view(p, found, piece_by_promo) for p in promos], onsite=[s.onsite_view(c, found) for c in checks],
    )
