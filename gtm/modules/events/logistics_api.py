"""An event's logistics tabs: /events/{id}/logistics/*, plus the standing goodies inventory at /event-goodies."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from gtm.modules.events import logistics_goodies as goodies
from gtm.modules.events import logistics_na as na
from gtm.modules.events import logistics_service as service
from gtm.modules.events import logistics_tasks as tasks
from gtm.modules.events import promotion_piece
from gtm.modules.events.logistics_models import (
    EventBoothItemRecord, EventGoodiesAllocRecord, EventOnsiteCheckRecord, EventPromotionRecord, EventShipmentRecord, EventTravellerRecord,
)
from gtm.modules.events.logistics_overview import overview
from gtm.modules.events.logistics_schemas import (
    AllocationChange, AllocationCreate, BoothItemChange, BoothItemCreate, GoodiesAsk, GoodiesSuggestion, InventoryChange, InventoryCreate, InventoryItem,
    Logistics, OnsiteCheckChange, SectionChange, OnsiteCheckCreate, PromotionChange, PromotionCreate, ShipmentChange, ShipmentCreate, TravellerChange, TravellerCreate,
)
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

CAPABILITY = "manage_event_logistics"
router = APIRouter(prefix="/events/{event_id}/logistics", tags=["event logistics"])
inventory_router = APIRouter(prefix="/event-goodies", tags=["event logistics"])


def _may_edit(actor: Actor) -> None:
    if not actor.can(CAPABILITY):
        raise Forbidden("Running event logistics isn't part of your role.")


@router.get("", response_model=Logistics)
async def event_logistics_read_logistics(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Logistics:
    """Everything for the event's logistics tabs. Anyone can read it."""
    return await overview(session, event_id, actor.can(CAPABILITY), utc_now_naive())


@router.put("/sections/{section}", response_model=Logistics)
async def event_logistics_set_section(event_id: uuid.UUID, section: str, body: SectionChange, session: DbSession, actor: CurrentActor) -> Logistics:
    """Mark a whole section Not Applicable for this event (or bring it back). Its rows are kept; it never counts as incomplete while it is off."""
    _may_edit(actor)
    await na.set_section(session, event_id, section, body.not_applicable, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.post("/travellers", response_model=Logistics, status_code=status.HTTP_201_CREATED)
async def event_logistics_add_traveller(event_id: uuid.UUID, body: TravellerCreate, session: DbSession, actor: CurrentActor) -> Logistics:
    _may_edit(actor)
    await service.add_traveller(session, event_id, body, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.patch("/travellers/{traveller_id}", response_model=Logistics)
async def event_logistics_change_traveller(event_id: uuid.UUID, traveller_id: uuid.UUID, body: TravellerChange, session: DbSession, actor: CurrentActor) -> Logistics:
    _may_edit(actor)
    await service.change_traveller(session, event_id, traveller_id, body, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.delete("/travellers/{traveller_id}", status_code=status.HTTP_204_NO_CONTENT)
async def event_logistics_remove_traveller(event_id: uuid.UUID, traveller_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _may_edit(actor)
    row = await service.row_of(session, EventTravellerRecord, event_id, traveller_id)
    await tasks.close(session, "traveller", row.id, utc_now_naive())  # a removed item leaves no open task behind
    await session.delete(row)
    await session.commit()


@router.post("/booth/generate", response_model=Logistics)
async def event_logistics_generate_booth(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Logistics:
    """Add the default booth checklist's items this event doesn't have yet. Safe to press again."""
    _may_edit(actor)
    await service.generate_booth(session, event_id, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.post("/booth", response_model=Logistics, status_code=status.HTTP_201_CREATED)
async def event_logistics_add_booth_item(event_id: uuid.UUID, body: BoothItemCreate, session: DbSession, actor: CurrentActor) -> Logistics:
    _may_edit(actor)
    await service.add_booth_item(session, event_id, body, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.patch("/booth/{item_id}", response_model=Logistics)
async def event_logistics_change_booth_item(event_id: uuid.UUID, item_id: uuid.UUID, body: BoothItemChange, session: DbSession, actor: CurrentActor) -> Logistics:
    _may_edit(actor)
    await service.change_booth_item(session, event_id, item_id, body, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.delete("/booth/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def event_logistics_remove_booth_item(event_id: uuid.UUID, item_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _may_edit(actor)
    row = await service.row_of(session, EventBoothItemRecord, event_id, item_id)
    await tasks.close(session, "booth", row.id, utc_now_naive())  # a removed item leaves no open task behind
    await session.delete(row)
    await session.commit()


@router.post("/goodies", response_model=Logistics, status_code=status.HTTP_201_CREATED)
async def event_logistics_allocate_goodies(event_id: uuid.UUID, body: AllocationCreate, session: DbSession, actor: CurrentActor) -> Logistics:
    _may_edit(actor)
    await goodies.allocate(session, event_id, body, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.patch("/goodies/{alloc_id}", response_model=Logistics)
async def event_logistics_change_allocation(event_id: uuid.UUID, alloc_id: uuid.UUID, body: AllocationChange, session: DbSession, actor: CurrentActor) -> Logistics:
    _may_edit(actor)
    await goodies.change_allocation(session, event_id, alloc_id, body, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.delete("/goodies/{alloc_id}", status_code=status.HTTP_204_NO_CONTENT)
async def event_logistics_remove_allocation(event_id: uuid.UUID, alloc_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _may_edit(actor)
    await session.delete(await service.row_of(session, EventGoodiesAllocRecord, event_id, alloc_id))
    await session.commit()


@router.get("/goodies/suggestion", response_model=GoodiesSuggestion)
async def event_logistics_goodies_suggestion(event_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> GoodiesSuggestion:
    """What the goodies agent last suggested for this event. A suggestion only: nothing is allocated from it."""
    return await goodies.suggestion(session, event_id)


@router.post("/goodies/suggest", response_model=GoodiesAsk, status_code=status.HTTP_202_ACCEPTED)
async def event_logistics_ask_for_goodies_suggestion(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> GoodiesAsk:
    """Ask the goodies agent how many of each item to take. Refused while its Studio job is off, which is how it ships."""
    _may_edit(actor)
    run = await goodies.ask(session, event_id, actor.user_id, utc_now_naive())
    await session.commit()
    return GoodiesAsk(run_id=run.id)


@router.post("/shipments", response_model=Logistics, status_code=status.HTTP_201_CREATED)
async def event_logistics_add_shipment(event_id: uuid.UUID, body: ShipmentCreate, session: DbSession, actor: CurrentActor) -> Logistics:
    _may_edit(actor)
    await service.add_shipment(session, event_id, body, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.patch("/shipments/{shipment_id}", response_model=Logistics)
async def event_logistics_change_shipment(event_id: uuid.UUID, shipment_id: uuid.UUID, body: ShipmentChange, session: DbSession, actor: CurrentActor) -> Logistics:
    _may_edit(actor)
    await service.change_shipment(session, event_id, shipment_id, body, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.delete("/shipments/{shipment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def event_logistics_remove_shipment(event_id: uuid.UUID, shipment_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _may_edit(actor)
    row = await service.row_of(session, EventShipmentRecord, event_id, shipment_id)
    await tasks.close(session, "shipment", row.id, utc_now_naive())  # a removed item leaves no open task behind
    await session.delete(row)
    await session.commit()


@router.post("/promotions", response_model=Logistics, status_code=status.HTTP_201_CREATED)
async def event_logistics_add_promotion(event_id: uuid.UUID, body: PromotionCreate, session: DbSession, actor: CurrentActor) -> Logistics:
    _may_edit(actor)
    await service.add_promotion(session, event_id, body, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.patch("/promotions/{promotion_id}", response_model=Logistics)
async def event_logistics_change_promotion(event_id: uuid.UUID, promotion_id: uuid.UUID, body: PromotionChange, session: DbSession, actor: CurrentActor) -> Logistics:
    _may_edit(actor)
    await service.change_promotion(session, event_id, promotion_id, body, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.post("/promotions/{promotion_id}/piece", response_model=Logistics)
async def event_logistics_open_promotion_piece(event_id: uuid.UUID, promotion_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Logistics:
    """Open the Review and send piece for a promotion item (once; asking again returns the same piece). Marketing people only. Nothing is published or sent."""
    _may_edit(actor)
    await promotion_piece.open_piece(session, event_id, promotion_id, actor, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.delete("/promotions/{promotion_id}", status_code=status.HTTP_204_NO_CONTENT)
async def event_logistics_remove_promotion(event_id: uuid.UUID, promotion_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _may_edit(actor)
    await session.delete(await service.row_of(session, EventPromotionRecord, event_id, promotion_id))
    await session.commit()


@router.post("/onsite/generate", response_model=Logistics)
async def event_logistics_generate_onsite(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Logistics:
    """Add the QR code, scanner licence and phone capture tests this event doesn't have yet."""
    _may_edit(actor)
    await service.generate_onsite(session, event_id, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.post("/onsite", response_model=Logistics, status_code=status.HTTP_201_CREATED)
async def event_logistics_add_onsite_check(event_id: uuid.UUID, body: OnsiteCheckCreate, session: DbSession, actor: CurrentActor) -> Logistics:
    _may_edit(actor)
    await service.add_onsite(session, event_id, body, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.patch("/onsite/{check_id}", response_model=Logistics)
async def event_logistics_change_onsite_check(event_id: uuid.UUID, check_id: uuid.UUID, body: OnsiteCheckChange, session: DbSession, actor: CurrentActor) -> Logistics:
    _may_edit(actor)
    await service.change_onsite(session, event_id, check_id, body, actor.user_id, utc_now_naive())
    await session.commit()
    return await overview(session, event_id, True, utc_now_naive())


@router.delete("/onsite/{check_id}", status_code=status.HTTP_204_NO_CONTENT)
async def event_logistics_remove_onsite_check(event_id: uuid.UUID, check_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _may_edit(actor)
    await session.delete(await service.row_of(session, EventOnsiteCheckRecord, event_id, check_id))
    await session.commit()


# ---- The standing inventory ----

@inventory_router.get("", response_model=list[InventoryItem])
async def event_goods_list_goodies_inventory(session: DbSession, _actor: CurrentActor) -> list[InventoryItem]:
    return await goodies.inventory(session, utc_now_naive().date())


@inventory_router.post("", response_model=list[InventoryItem], status_code=status.HTTP_201_CREATED)
async def event_goods_add_goodies_item(body: InventoryCreate, session: DbSession, actor: CurrentActor) -> list[InventoryItem]:
    _may_edit(actor)
    await goodies.add_item(session, body, utc_now_naive())
    await session.commit()
    return await goodies.inventory(session, utc_now_naive().date())


@inventory_router.patch("/{item_id}", response_model=list[InventoryItem])
async def event_goods_change_goodies_item(item_id: uuid.UUID, body: InventoryChange, session: DbSession, actor: CurrentActor) -> list[InventoryItem]:
    _may_edit(actor)
    await goodies.change_item(session, item_id, body, utc_now_naive())
    await session.commit()
    return await goodies.inventory(session, utc_now_naive().date())


@inventory_router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def event_goods_remove_goodies_item(item_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _may_edit(actor)
    await goodies.remove_item(session, item_id)
    await session.commit()
