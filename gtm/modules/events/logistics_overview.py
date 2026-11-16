"""Everything an event's logistics tabs show, in one read."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import logistics_goodies as goodies
from gtm.modules.events import logistics_service as s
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
    items = [item for t in views for item in t.items if item.status != "not_needed"]
    summary = LogisticsSummary(
        travel_items_total=len(items), travel_items_done=sum(i.status == "done" for i in items),
        booth_total=len(booth), booth_decided=sum(b.status is not None for b in booth), booth_covered=sum(b.status == "covered_by_package" for b in booth),
        goodies_short=len({g.item_id for g in gifts if g.shortfall}), shipments_open=sum(x.status not in ("delivered", "returned") for x in ships),
        promotion_total=len(promos), promotion_done=sum(p.status == "done" for p in promos), onsite_total=len(checks), onsite_done=sum(c.status == "done" for c in checks),
    )
    return Logistics(
        can_edit=can_edit, event_type=event.type, summary=summary, travellers=views, booth=[s.booth_view(b, found) for b in booth], goodies=gifts, shipments=[s.shipment_view(x, found) for x in ships],
        promotions=[s.promotion_view(p, found, piece_by_promo) for p in promos], onsite=[s.onsite_view(c, found) for c in checks],
    )
