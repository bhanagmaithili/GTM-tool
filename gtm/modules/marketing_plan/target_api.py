"""PUT a channel's Target output. The channel's owner, Raghav and admins may set it, not only marketing admins; the workspace must be Marketing."""
from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field

from gtm.modules.marketing_plan import service, target
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.marketing_plan.schemas import PlanChannelRow
from gtm.platform import workspace
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound

router = APIRouter(tags=["marketing control panel"])


class TargetBody(BaseModel):
    count: int | None = Field(None, ge=1, le=target.MAX_COUNT, description="How many per period; leave empty for once or to clear the target.")
    per: str | None = Field(None, description="week, fortnight, month or once; empty clears the target.")


@router.put("/channels/{channel_id}/target", response_model=PlanChannelRow)
async def control_set_channel_target(channel_id: uuid.UUID, body: TargetBody, session: DbSession, actor: CurrentActor) -> PlanChannelRow:
    """Set or clear the channel's Target output (for example 1 per fortnight). The owner of the channel, Raghav and admins may; the sequences on it follow it."""
    if workspace.current(session) != workspace.MARKETING:
        raise Forbidden("The Control panel is in the Marketing workspace.")
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        raise NotFound("That channel isn't in the plan.")
    target.require(actor, channel)
    motion = await session.get(MotionRecord, channel.motion_id)
    await target.set_target(session, motion, channel, actor.user_id, body.count, body.per)
    await session.commit()
    return next(c for c in (await service.motion_page(session, motion.key, "week")).channels if c.id == channel_id)
