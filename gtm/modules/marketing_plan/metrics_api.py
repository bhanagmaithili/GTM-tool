"""CP1f: results tile editing, manual entry with source and as-of, and outside-tool metric values. Marketing admins only; nothing here sends."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from gtm.modules.marketing_plan import edit, metrics_service as svc
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.modules.marketing_plan.metric_schemas import PlanMetricBody, PlanMetricList, PlanMetricValue, PlanTileBody, PlanTileChange, PlanTileConfig, PlanTileConfigList, PlanValueBody
from gtm.platform.db import DbSession
from gtm.platform.identity import UserRecord

router = APIRouter(tags=["marketing control panel"])


@router.get("/motions/{key}/tiles", response_model=PlanTileConfigList)
async def control_tiles(key: str, session: DbSession, actor: MarketingAdmin) -> PlanTileConfigList:
    """The motion's results tiles as configured: where each number comes from, its target and its current value."""
    return await svc.listing(session, await edit.motion_of(session, key))


@router.post("/motions/{key}/tiles", response_model=PlanTileConfig, status_code=201)
async def control_add_tile(key: str, body: PlanTileBody, session: DbSession, actor: MarketingAdmin) -> PlanTileConfig:
    motion = await edit.motion_of(session, key)
    tile = await svc.add_tile(session, motion, actor.user_id, body.model_dump())
    tile_id = tile.id
    await session.commit()
    return next(t for t in (await svc.listing(session, motion)).items if t.id == tile_id)


@router.patch("/tiles/{tile_id}", response_model=PlanTileConfig)
async def control_change_tile(tile_id: uuid.UUID, body: PlanTileChange, session: DbSession, actor: MarketingAdmin) -> PlanTileConfig:
    """Change a tile's label, source, target, context or window. Only the fields sent change."""
    motion, tile = await svc.tile_of(session, tile_id)
    await svc.change_tile(session, motion, tile, actor.user_id, body.model_dump(exclude_unset=True))
    await session.commit()
    return next(t for t in (await svc.listing(session, motion)).items if t.id == tile_id)


@router.delete("/tiles/{tile_id}", status_code=204)
async def control_delete_tile(tile_id: uuid.UUID, session: DbSession, actor: MarketingAdmin) -> None:
    motion, tile = await svc.tile_of(session, tile_id)
    await svc.delete_tile(session, motion, tile, actor.user_id)
    await session.commit()


@router.put("/tiles/{tile_id}/value", response_model=PlanTileConfig)
async def control_enter_tile_value(tile_id: uuid.UUID, body: PlanValueBody, session: DbSession, actor: MarketingAdmin) -> PlanTileConfig:
    """Type a number into a manual or metric tile. Its source and the date it is true for are required."""
    motion, tile = await svc.tile_of(session, tile_id)
    await svc.enter_tile_value(session, motion, tile, actor.user_id, body)
    await session.commit()
    return next(t for t in (await svc.listing(session, motion)).items if t.id == tile_id)


@router.post("/metrics", response_model=PlanMetricValue, status_code=201)
async def control_add_metric(body: PlanMetricBody, session: DbSession, actor: MarketingAdmin) -> PlanMetricValue:
    """Add an outside-tool number (GA4, Recotap, Brevo...) under a metric key, with its source and as-of. History is kept."""
    row = await svc.add_metric(session, actor.user_id, body)
    await session.commit()
    return svc.view(row, await session.scalar(select(UserRecord.name).where(UserRecord.id == actor.user_id)))


@router.get("/metrics", response_model=PlanMetricList)
async def control_metrics(session: DbSession, actor: MarketingAdmin, metric_key: Annotated[str | None, Query(description="Only this metric.")] = None) -> PlanMetricList:
    return await svc.history(session, metric_key)
