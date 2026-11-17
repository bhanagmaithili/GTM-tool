"""CP1f writes: tile configuration, typed values with source and as-of, and the metric history. Each one leaves a trail row and a Review log line."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import crm_event_readers, crm_lead_readers, crm_readers, edit, trail
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.metric_schemas import ENTRY_KINDS, KIND_HELP, PlanMetricBody, PlanMetricList, PlanEventChoice, PlanMetricValue, PlanSourceChoice, PlanTileConfig, PlanTileConfigList, PlanValueBody
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord, TileRecord
from gtm.modules.marketing_plan.tile_values import apply
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive


def config(t: TileRecord) -> PlanTileConfig:
    return PlanTileConfig(
        id=t.id, label=t.label, source_kind=t.source_kind, source_ref=t.source_ref, target=float(t.target) if t.target is not None else None, context=t.context, window_days=t.window_days,
        sort_order=t.sort_order, value=float(t.value) if t.value is not None else None, value_source=t.value_source, value_as_of=t.value_as_of, can_enter=t.source_kind in ENTRY_KINDS,
        help=KIND_HELP.get(t.source_kind, ""),
    )  # fmt: skip


async def listing(session: AsyncSession, motion: MotionRecord) -> PlanTileConfigList:
    tiles = list((await session.scalars(select(TileRecord).where(TileRecord.motion_id == motion.id).order_by(TileRecord.sort_order, TileRecord.label))).all())
    await apply(session, tiles)
    return PlanTileConfigList(items=[config(t) for t in tiles], kinds=KIND_HELP, crm_readers=crm_readers.LABELS, event_readers=list(crm_event_readers.EVENT_READERS), events=[PlanEventChoice(**e) for e in await crm_event_readers.choices(session)],
                            source_readers=list(crm_lead_readers.SOURCE_READERS), lead_sources=[PlanSourceChoice(**s) for s in await crm_lead_readers.choices(session)])


async def tile_of(session: AsyncSession, tile_id: uuid.UUID) -> tuple[MotionRecord, TileRecord]:
    tile = await session.get(TileRecord, tile_id)
    if tile is None:
        raise NotFound("That tile isn't in the plan.")
    return await session.get(MotionRecord, tile.motion_id), tile


def _crm_ok(kind: str | None, ref: str | None) -> None:
    if kind == "crm_record" and not crm_readers.valid(ref):
        raise Unprocessable("Pick one of the CRM readers for this tile (an event reader also needs its event).")


def _clean(body: dict[str, Any]) -> dict[str, Any]:
    out = {k: (v.strip() or None if isinstance(v, str) else v) for k, v in body.items()}
    if out.get("source_kind") == "metric" and "source_ref" in out and not out["source_ref"]:
        raise Unprocessable("A metric tile needs its metric key.")
    if out.get("source_kind") == "asset_metric" and "source_ref" in out and not out["source_ref"]:
        raise Unprocessable("An asset metric tile needs the metric name, e.g. clicks.")
    return out


async def add_tile(session: AsyncSession, motion: MotionRecord, actor_id: uuid.UUID, body: dict[str, Any]) -> TileRecord:
    data = _clean(body)
    if not data.get("label"):
        raise Unprocessable("A tile needs a label.")
    if data.get("source_kind") in ("metric", "asset_metric") and not data.get("source_ref"):
        raise Unprocessable("This kind of tile needs its metric key or name.")
    _crm_ok(data.get("source_kind"), data.get("source_ref"))
    last = await session.scalar(select(TileRecord.sort_order).where(TileRecord.motion_id == motion.id).order_by(TileRecord.sort_order.desc()).limit(1))
    tile = TileRecord(motion_id=motion.id, sort_order=(last or 0) + 1, **data)
    session.add(tile)
    await session.flush()
    trail.created(session, by=actor_id, motion_id=motion.id, kind="tile", record_id=tile.id, name=tile.label)
    trail.log(session, by=actor_id, motion_id=motion.id, kind="edit", text=f"Added the results tile '{tile.label}'.")
    return tile


async def change_tile(session: AsyncSession, motion: MotionRecord, tile: TileRecord, actor_id: uuid.UUID, body: dict[str, Any]) -> None:
    data = _clean(body)
    if "label" in data and not data["label"]:
        raise Unprocessable("A tile needs a label.")
    diffs = {name: (getattr(tile, name), value) for name, value in data.items()}
    trail.changes(session, by=actor_id, motion_id=motion.id, kind="tile", record_id=tile.id, action="edit", diffs=diffs)
    for name, value in data.items():
        setattr(tile, name, value)
    if data.get("source_kind") in ("metric", "asset_metric") and not tile.source_ref:
        raise Unprocessable("This kind of tile needs its metric key or name.")
    if "source_kind" in data or "source_ref" in data:  # a tile seeded with no source can be renamed or given a target without touching its source
        _crm_ok(tile.source_kind, tile.source_ref)
    if diffs:
        trail.log(session, by=actor_id, motion_id=motion.id, kind="edit", text=f"Changed the results tile '{tile.label}': {', '.join(sorted(data))}.")


async def delete_tile(session: AsyncSession, motion: MotionRecord, tile: TileRecord, actor_id: uuid.UUID) -> None:
    trail.changes(session, by=actor_id, motion_id=motion.id, kind="tile", record_id=tile.id, action="delete", diffs={"name": (tile.label, None)})
    trail.log(session, by=actor_id, motion_id=motion.id, kind="edit", text=f"Removed the results tile '{tile.label}'.")
    await session.delete(tile)


def _checked(body: PlanValueBody) -> tuple[str, datetime]:
    source = body.source.strip()
    if not source:
        raise Unprocessable("Say where the number came from.")
    as_of = body.as_of.replace(tzinfo=None) if body.as_of.tzinfo is None else body.as_of.astimezone(timezone.utc).replace(tzinfo=None)
    if as_of > utc_now_naive():
        raise Unprocessable("The as-of date can't be in the future.")
    return source, as_of


async def enter_tile_value(session: AsyncSession, motion: MotionRecord, tile: TileRecord, actor_id: uuid.UUID, body: PlanValueBody) -> None:
    """Type a number in. A manual tile keeps it on the tile; a metric tile stores it as a new metric value, so the history stays."""
    if tile.source_kind not in ENTRY_KINDS:
        raise Unprocessable("This tile is computed; its number can't be typed in.")
    source, as_of = _checked(body)
    if tile.source_kind == "metric":
        session.add(MetricValueRecord(metric_key=tile.source_ref, motion_id=motion.id, value=body.value, unit=body.unit, as_of=as_of, source=source, note=body.note, entered_by_id=actor_id))
    else:
        trail.changes(session, by=actor_id, motion_id=motion.id, kind="tile", record_id=tile.id, action="edit", diffs={"value": (tile.value, body.value), "value_source": (tile.value_source, source)})
        tile.value, tile.value_source, tile.value_as_of = body.value, source, as_of
    trail.log(session, by=actor_id, motion_id=motion.id, kind="edit", text=f"Entered {body.value:g} for '{tile.label}' (source: {source}, as of {as_of:%d %b %Y}).")


async def add_metric(session: AsyncSession, actor_id: uuid.UUID, body: PlanMetricBody) -> MetricValueRecord:
    source, as_of = _checked(body)
    motion_id = (await edit.motion_of(session, body.motion_key)).id if body.motion_key else None
    if body.channel_id and await session.get(ChannelRecord, body.channel_id) is None:
        raise NotFound("That channel isn't in the plan.")
    key = body.metric_key.strip().lower().replace(" ", "_")
    row = MetricValueRecord(metric_key=key, motion_id=motion_id, channel_id=body.channel_id, value=body.value, unit=body.unit, as_of=as_of, source=source, note=body.note, entered_by_id=actor_id)
    session.add(row)
    if motion_id:
        trail.log(session, by=actor_id, motion_id=motion_id, kind="edit", text=f"Entered {body.value:g} for metric {key} (source: {source}, as of {as_of:%d %b %Y}).")
    return row


async def history(session: AsyncSession, metric_key: str | None, limit: int = 200) -> PlanMetricList:
    query = select(MetricValueRecord, UserRecord.name).outerjoin(UserRecord, UserRecord.id == MetricValueRecord.entered_by_id).order_by(MetricValueRecord.as_of.desc(), MetricValueRecord.created_at.desc()).limit(limit)
    if metric_key:
        query = query.where(MetricValueRecord.metric_key == metric_key)
    return PlanMetricList(items=[view(row, name) for row, name in (await session.execute(query)).all()])


def view(row: MetricValueRecord, name: str | None) -> PlanMetricValue:
    return PlanMetricValue(id=row.id, metric_key=row.metric_key, value=float(row.value), unit=row.unit, as_of=row.as_of, source=row.source, note=row.note, entered_by=name, created_at=row.created_at)
