"""The sources research runs read, for admins: the list, a row's address and on/off, and the switch that sends their state to Studio."""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing import source_state
from gtm.modules.sourcing.source_models import CHANNELS, MOTIONS, SourcingSourceRecord
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Forbidden, NotFound
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/sourcing-sources", tags=["sourcing"])
_s = SourcingSourceRecord


class SourceRead(BaseModel):
    model_config = {"from_attributes": True}

    source_id: str
    channel: str
    motion: str
    name: str
    url_or_query: str
    geo: str | None
    params: dict[str, Any]
    enabled: bool
    priority: int
    total_pages: int | None
    next_page: int
    last_mined_at: datetime | None
    last_new_count: int
    last_seen_count: int
    empty_streak: int
    exhausted: bool
    exhausted_until: date | None
    last_status: str | None
    last_error: str | None
    error_streak: int
    updated_at: datetime


class SourcePage(BaseModel):
    items: list[SourceRead]
    total: int
    limit: int
    offset: int


class SourceCreate(BaseModel):
    source_id: str
    channel: str = Field(description=f"One of {', '.join(CHANNELS)}.")
    motion: str = Field(description=f"One of {', '.join(MOTIONS)}.")
    name: str = ""
    url_or_query: str
    geo: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = False
    priority: int = 100
    total_pages: int | None = Field(None, ge=1)


class SourcePatch(BaseModel):
    enabled: bool | None = None
    url_or_query: str | None = None
    name: str | None = None
    geo: str | None = None
    params: dict[str, Any] | None = None
    priority: int | None = None
    total_pages: int | None = Field(None, ge=1)
    confirm_reset: bool = Field(False, description="Changing the address starts the source again from page 1; this says that is understood.")


class MotionSize(BaseModel):
    motion: str
    rows_sent: int
    bytes_sent: int


class SourceOverview(BaseModel):
    send_state: bool
    sizes: list[MotionSize]
    limits: dict[str, int]


class SendChange(BaseModel):
    on: bool


def _admin(actor: Any) -> None:
    if not actor.is_admin:
        raise Forbidden("The sources are for admins.")


async def _found(session: Any, source_id: str) -> SourcingSourceRecord:
    row = await session.scalar(select(_s).where(_s.source_id == source_id))
    if row is None:
        raise NotFound("There's no source with that id.")
    return row


def _start_over(row: SourcingSourceRecord) -> None:
    row.next_page, row.empty_streak, row.exhausted, row.exhausted_until, row.error_streak = 1, 0, False, None, 0
    row.last_mined_at, row.last_new_count, row.last_seen_count, row.last_status, row.last_error, row.last_run_id = None, 0, 0, None, None, None


@router.get("", response_model=SourcePage)
async def list_sources(
    session: DbSession, actor: CurrentActor, motion: str | None = None, channel: str | None = None, enabled: bool | None = None, exhausted: bool | None = None, q: str | None = None,
    limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
) -> SourcePage:  # fmt: skip
    _admin(actor)
    where = []
    if motion:
        where.append(_s.motion == motion)
    if channel:
        where.append(_s.channel == channel)
    if enabled is not None:
        where.append(_s.enabled.is_(enabled))
    if exhausted is not None:
        where.append(_s.exhausted.is_(exhausted))
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        where.append(or_(func.lower(_s.source_id).like(like), func.lower(_s.name).like(like), func.lower(_s.url_or_query).like(like)))
    total = int(await session.scalar(select(func.count()).select_from(_s).where(*where)) or 0)
    rows = (await session.scalars(select(_s).where(*where).order_by(_s.motion, _s.channel, _s.source_id).limit(limit).offset(offset))).all()
    return SourcePage(items=[SourceRead.model_validate(row) for row in rows], total=total, limit=limit, offset=offset)


@router.get("/overview", response_model=SourceOverview)
async def overview(session: DbSession, actor: CurrentActor) -> SourceOverview:
    """Whether the state is sent, and how much of it each motion's run would be sent."""
    _admin(actor)
    today = utc_now_naive().date()
    sizes = []
    for motion in MOTIONS:
        rows = await source_state.payload_rows(session, motion, today)
        sizes.append(MotionSize(motion=motion, rows_sent=len(rows), bytes_sent=len(json.dumps(rows, default=str).encode())))
    return SourceOverview(send_state=await source_state.enabled(session), sizes=sizes, limits={"max_rows": source_state.MAX_ROWS, "byte_budget": source_state.BYTE_BUDGET})


@router.put("/send-state", response_model=SourceOverview)
async def set_send_state(body: SendChange, session: DbSession, actor: CurrentActor) -> SourceOverview:
    _admin(actor)
    row = await sourcing_settings.load(session)
    row.source_state_on, row.updated_by_id, row.updated_at = body.on, actor.user_id, utc_now_naive()
    await session.commit()
    return await overview(session, actor)


@router.post("", response_model=SourceRead, status_code=201)
async def add_source(body: SourceCreate, session: DbSession, actor: CurrentActor) -> SourceRead:
    _admin(actor)
    source_state.check_fields(source_id=body.source_id, channel=body.channel, motion=body.motion, url_or_query=body.url_or_query, params=body.params)
    if await session.scalar(select(_s.id).where(_s.source_id == body.source_id)) is not None:
        raise Conflict("A source with that id already exists.")
    row = _s(source_id=body.source_id, channel=body.channel, motion=body.motion, name=body.name.strip()[:200], url_or_query=body.url_or_query.strip(), geo=body.geo, params=body.params, enabled=body.enabled, priority=body.priority, total_pages=body.total_pages, updated_by_id=actor.user_id)
    session.add(row)
    await session.commit()
    return SourceRead.model_validate(row)


@router.patch("/{source_id}", response_model=SourceRead)
async def change_source(source_id: str, body: SourcePatch, session: DbSession, actor: CurrentActor) -> SourceRead:
    _admin(actor)
    row = await _found(session, source_id)
    source_state.check_fields(url_or_query=body.url_or_query, params=body.params)
    new_url = body.url_or_query.strip() if body.url_or_query is not None else None
    if new_url is not None and new_url != row.url_or_query:
        if (row.last_mined_at is not None or row.next_page > 1 or row.exhausted) and not body.confirm_reset:
            raise Conflict("Changing the address starts this source again from page 1. Send it again with confirm_reset to do that.")
        row.url_or_query = new_url
        _start_over(row)
    for name in ("enabled", "name", "geo", "params", "priority", "total_pages"):
        value = getattr(body, name)
        if value is not None:
            setattr(row, name, value.strip()[:200] if name == "name" else value)
    row.updated_by_id, row.updated_at = actor.user_id, utc_now_naive()
    await session.commit()
    return SourceRead.model_validate(row)


@router.post("/{source_id}/reset", response_model=SourceRead)
async def reset_source(source_id: str, session: DbSession, actor: CurrentActor) -> SourceRead:
    """Back to the start: page 1, no streaks, not exhausted. The address and on/off stay."""
    _admin(actor)
    row = await _found(session, source_id)
    _start_over(row)
    row.updated_by_id, row.updated_at = actor.user_id, utc_now_naive()
    await session.commit()
    return SourceRead.model_validate(row)
