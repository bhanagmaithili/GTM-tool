"""Goals: marketing admins only (the CEO by role, Raghav by name). One record per goal, shared by the Goals page and the channel page."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query

from gtm.modules.marketing_goals import service, vocabulary
from gtm.modules.marketing_goals.schemas import ChannelGoals, GoalBody, GoalChange, GoalList, GoalOptions, GoalView, TargetChange
from gtm.modules.marketing_goals.output import output_goal
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing/goals", tags=["marketing goals"])


async def _one(session: DbSession, goal_id: uuid.UUID) -> GoalView:
    return (await service.views(session, [await service._goal(session, goal_id)]))[0]


@router.get("/options", response_model=GoalOptions)
async def goal_options(session: DbSession, actor: MarketingAdmin) -> GoalOptions:
    return GoalOptions(applies=await service.applies_choices(session), people=await service.people(session), levels=list(vocabulary.LEVELS), categories=list(vocabulary.CATEGORIES), metrics=vocabulary.METRICS, measured=vocabulary.MEASURED_LABEL, effective_from=vocabulary.EFFECTIVE_LABEL, red_below=vocabulary.RED_BELOW, orange_below=vocabulary.ORANGE_BELOW)


@router.get("", response_model=GoalList)
async def list_goals(
    session: DbSession, actor: MarketingAdmin, level: str | None = Query(None), owner: uuid.UUID | None = Query(None), applies_to: str | None = Query(None), archived: bool = Query(False)
) -> GoalList:
    return GoalList(items=await service.listing(session, level=level, owner=owner, applies_to=applies_to, archived=archived))


@router.post("", response_model=GoalView, status_code=201)
async def add_goal(body: GoalBody, session: DbSession, actor: MarketingAdmin) -> GoalView:
    goal = await service.add_goal(session, actor.user_id, body)
    await session.commit()
    return await _one(session, goal.id)


@router.get("/by-channel/{channel_id}", response_model=ChannelGoals)
async def channel_goals(channel_id: uuid.UUID, session: DbSession, actor: MarketingAdmin) -> ChannelGoals:
    own, higher = await service.for_channel(session, channel_id)
    channel = await session.get(ChannelRecord, channel_id)
    return ChannelGoals(category=service.category_of(channel), output=output_goal(channel), channel_goals=own, counts_toward=higher)


@router.get("/{goal_id}", response_model=GoalView)
async def get_goal(goal_id: uuid.UUID, session: DbSession, actor: MarketingAdmin) -> GoalView:
    return await _one(session, goal_id)


@router.put("/{goal_id}", response_model=GoalView)
async def change_goal(goal_id: uuid.UUID, body: GoalChange, session: DbSession, actor: MarketingAdmin) -> GoalView:
    """Owner and colour thresholds. The target is changed with POST .../targets; the level, metric and measure never change."""
    await service.change_goal(session, goal_id, body)
    await session.commit()
    return await _one(session, goal_id)


@router.post("/{goal_id}/targets", response_model=GoalView, status_code=201)
async def change_target(goal_id: uuid.UUID, body: TargetChange, session: DbSession, actor: MarketingAdmin) -> GoalView:
    """Add a new target from an effective date. Earlier periods keep the target that applied then."""
    await service.change_target(session, actor.user_id, goal_id, body)
    await session.commit()
    return await _one(session, goal_id)


@router.delete("/{goal_id}", response_model=GoalView)
async def archive_goal(goal_id: uuid.UUID, session: DbSession, actor: MarketingAdmin) -> GoalView:
    """Archives the goal (it keeps its history); a goal is never deleted."""
    await service.archive(session, goal_id)
    await session.commit()
    return await _one(session, goal_id)
