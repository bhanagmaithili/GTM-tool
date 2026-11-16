"""The Control panel's write endpoints and the Review log. Marketing admins only; each write commits once and leaves its trail."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query
from sqlalchemy import select

from gtm.modules.marketing_plan import campaigns, edit, edit_items, service
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.modules.marketing_plan.edit_schemas import (
    ChannelBody, ChannelChange, ChannelState, ChannelStateResult, ItemBody, CampaignChoice, ItemChange, PlanItemPosted, MotionChange, PlanItemResult, PlanLogEntry, PlanTrailEntry, VerdictBody,
)
from gtm.modules.marketing_plan.models import ChannelRecord, LogRecord, MotionRecord, TrailRecord
from gtm.modules.marketing_plan.schemas import PlanChannelRow, PlanMotionHeader
from gtm.platform.db import DbSession
from gtm.platform.errors import NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

router = APIRouter(tags=["marketing control panel"])


async def _page(session, key: str):
    page = await service.motion_page(session, key, "week")
    assert page is not None
    return page


async def _channel(session, channel_id: uuid.UUID) -> tuple[MotionRecord, ChannelRecord]:
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        raise NotFound("That channel isn't in the plan.")
    return await session.get(MotionRecord, channel.motion_id), channel


@router.put("/motions/{key}/verdict", response_model=PlanMotionHeader)
async def control_set_verdict(key: str, body: VerdictBody, session: DbSession, actor: MarketingAdmin) -> PlanMotionHeader:
    """Set or change the verdict. The reason is required; who and when are recorded, and the Review log gets a line."""
    motion = await edit.motion_of(session, key)
    await edit.set_verdict(session, motion, actor.user_id, body.verdict, body.reason)
    await session.commit()
    return (await _page(session, key)).header


@router.patch("/motions/{key}", response_model=PlanMotionHeader)
async def control_change_motion(key: str, body: MotionChange, session: DbSession, actor: MarketingAdmin) -> PlanMotionHeader:
    """Change the motion's lead, goal or purpose. Only the fields sent change."""
    motion = await edit.motion_of(session, key)
    await edit.change_motion(session, motion, actor.user_id, body.model_dump(exclude_unset=True))
    await session.commit()
    return (await _page(session, key)).header


@router.post("/motions/{key}/channels", response_model=PlanChannelRow, status_code=201)
async def control_add_channel(key: str, body: ChannelBody, session: DbSession, actor: MarketingAdmin) -> PlanChannelRow:
    motion = await edit.motion_of(session, key)
    channel = await edit.add_channel(session, motion, actor.user_id, body.model_dump())
    await session.commit()
    return next(c for c in (await _page(session, key)).channels if c.id == channel.id)


@router.patch("/channels/{channel_id}", response_model=PlanChannelRow)
async def control_change_channel(channel_id: uuid.UUID, body: ChannelChange, session: DbSession, actor: MarketingAdmin) -> PlanChannelRow:
    """Edit a channel or reassign its owner. Only the fields sent change; the state moves through PUT .../state."""
    motion, channel = await _channel(session, channel_id)
    await edit.change_channel(session, motion, channel, actor.user_id, body.model_dump(exclude_unset=True))
    await session.commit()
    return next(c for c in (await _page(session, motion.key)).channels if c.id == channel_id)


@router.put("/channels/{channel_id}/state", response_model=ChannelStateResult)
async def control_set_channel_state(channel_id: uuid.UUID, body: ChannelState, session: DbSession, actor: MarketingAdmin) -> ChannelStateResult:
    """Park, block, restart or move a channel. Parking or blocking needs a reason and reports the open action items under it."""
    motion, channel = await _channel(session, channel_id)
    was_stopped = channel.state in edit.NEEDS_REASON
    open_items = await edit.set_channel_state(session, motion, channel, actor.user_id, body.state, body.reason)
    resumed = await edit.resume_after_restart(session, motion, channel, actor.user_id, was_stopped)
    await session.commit()
    return ChannelStateResult(channel=next(c for c in (await _page(session, motion.key)).channels if c.id == channel_id), open_items=open_items, resumed=resumed)


@router.post("/motions/{key}/items", response_model=PlanItemResult, status_code=201)
async def control_add_item(key: str, body: ItemBody, session: DbSession, actor: MarketingAdmin) -> PlanItemResult:
    """File a new action item under the motion. It is a Marketing task, so it lands in its owner's My day and Tasks."""
    motion = await edit.motion_of(session, key)
    task_id = await edit_items.add_item(session, motion, actor.user_id, body)
    await session.commit()
    return PlanItemResult(item=next(i for i in (await _page(session, key)).items if i.id == task_id))


@router.patch("/motions/{key}/items/{item_id}", response_model=PlanItemResult)
async def control_change_item(key: str, item_id: uuid.UUID, body: ItemChange, session: DbSession, actor: MarketingAdmin) -> PlanItemResult:
    """Edit, reassign or re-date an action item. Only the fields sent change; the owner's pages follow."""
    motion = await edit.motion_of(session, key)
    await edit_items.change_item(session, motion, item_id, actor.user_id, body.model_dump(exclude_unset=True))
    await session.commit()
    return PlanItemResult(item=next(i for i in (await _page(session, key)).items if i.id == item_id))


@router.get("/campaigns")
async def control_campaign_choices(session: DbSession, actor: MarketingAdmin) -> list[CampaignChoice]:
    """Outreach campaigns and marketing runs a Campaign item can point at. Read-only."""
    return [CampaignChoice(**c) for c in await campaigns.options(session)]


@router.post("/motions/{key}/items/{item_id}/posted", response_model=PlanItemResult)
async def control_mark_item_posted(key: str, item_id: uuid.UUID, body: PlanItemPosted, session: DbSession, actor: MarketingAdmin) -> PlanItemResult:
    """Mark as posted: closes the item and writes where it was posted (on its Review and send piece too). A person posts; nothing is sent from here."""
    motion = await edit.motion_of(session, key)
    await edit_items.mark_posted(session, motion, item_id, actor.user_id, body.url)
    await session.commit()
    return PlanItemResult(item=next(i for i in (await _page(session, key)).items if i.id == item_id))


async def _people(session) -> dict[uuid.UUID, PersonRef]:
    return {u.id: PersonRef(id=u.id, name=u.name) for u in (await session.scalars(select(UserRecord))).all()}


@router.get("/motions/{key}/log", response_model=list[PlanLogEntry])
async def control_review_log(key: str, session: DbSession, actor: MarketingAdmin, limit: int = Query(100, ge=1, le=500)) -> list[PlanLogEntry]:
    """What changed on the motion and why, newest first. Entries by the System are data loads."""
    motion = await edit.motion_of(session, key)
    people = await _people(session)
    rows = (await session.scalars(select(LogRecord).where(LogRecord.motion_id == motion.id).order_by(LogRecord.at.desc()).limit(limit))).all()
    return [PlanLogEntry(id=r.id, at=r.at, by=people.get(r.by_user_id) if r.by_user_id else None, kind=r.kind, text=r.text) for r in rows]


@router.get("/trail", response_model=list[PlanTrailEntry])
async def control_audit_trail(session: DbSession, actor: MarketingAdmin, record_id: uuid.UUID = Query(description="A motion, channel or action item."), limit: int = Query(100, ge=1, le=500)) -> list[PlanTrailEntry]:
    """The full trail of one record: who changed which field, from what to what, newest first."""
    people = await _people(session)
    rows = (await session.scalars(select(TrailRecord).where(TrailRecord.record_id == record_id).order_by(TrailRecord.at.desc()).limit(limit))).all()
    return [PlanTrailEntry(id=r.id, at=r.at, by=people.get(r.by_user_id) if r.by_user_id else None, record_kind=r.record_kind, action=r.action, field=r.field, old_value=r.old_value, new_value=r.new_value) for r in rows]
