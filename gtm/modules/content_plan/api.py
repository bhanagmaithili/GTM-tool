"""Content > Research API (M-2.8). Marketing only: Raghav and the CEO, or the named researcher. Reads stored Search Console rows; nothing is posted, sent or run."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query
from sqlalchemy import select

from gtm.modules.content_plan import access, flag, research
from gtm.modules.content_plan.schemas import ResearchKeywordsIn, ContentPlanAccess, ContentNewFlowIn, ContentNewFlowView, ContentPlanPeopleIn, ContentPlanPeople, ResearchItem, ResearchList, ResearchSuggestIn
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/content-plan", tags=["content-plan"])


async def _item(session: DbSession, run_id: uuid.UUID) -> ResearchItem:
    found, _ = await research.items(session)
    return next(i for i in found if i.run_id == run_id)


@router.get("/access", response_model=ContentPlanAccess)
async def my_access(session: DbSession, actor: CurrentActor) -> ContentPlanAccess:
    """What this person may open in Content. Anyone signed in may ask; everyone but the named people gets all False."""
    return ContentPlanAccess(**await access.my_access(session, actor))


@router.get("/people", response_model=ContentPlanPeople)
async def get_people(session: DbSession, _: access.Admin) -> ContentPlanPeople:
    named = await access.people(session)
    ids = {i for v in named.values() for i in v}
    return ContentPlanPeople(researchers=named["researchers"], planners=named["planners"], names=await research.names_of(session, ids))


@router.put("/people", response_model=ContentPlanPeople)
async def put_people(body: ContentPlanPeopleIn, session: DbSession, _: access.Admin) -> ContentPlanPeople:
    """Name the researcher and the planner by user id. Only active users; nothing is seeded."""
    change = {k: v for k, v in (("researchers", body.researchers), ("planners", body.planners)) if v is not None}
    wanted = {i for v in change.values() for i in v}
    active = set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_(wanted), UserRecord.is_active.is_(True)))).all()) if wanted else set()
    if wanted - active:
        raise Unprocessable("Name only active teammates.")
    named = await access.save_people(session, change)
    ids = {i for v in named.values() for i in v}
    return ContentPlanPeople(researchers=named["researchers"], planners=named["planners"], names=await research.names_of(session, ids))


@router.get("/new-flow", response_model=ContentNewFlowView)
async def get_new_flow(session: DbSession, _: access.Admin) -> ContentNewFlowView:
    return ContentNewFlowView(channels=sorted(await flag.channels_on(session)))


@router.put("/new-flow", response_model=ContentNewFlowView)
async def put_new_flow(body: ContentNewFlowIn, session: DbSession, _: access.Admin) -> ContentNewFlowView:
    """Switch one channel onto the new flow (off by default). Changes nothing on any existing sequence."""
    await flag.set_channel(session, body.channel, body.on)
    return ContentNewFlowView(channels=sorted(await flag.channels_on(session)))


@router.get("/research", response_model=ResearchList)
async def list_research(session: DbSession, _: access.Researcher, channel: str | None = Query(None, max_length=120), state: str | None = Query(None, pattern="^(none|suggested|approved|rejected)$")) -> ResearchList:
    found, channels = await research.items(session, channel=channel, state=state)
    return ResearchList(items=found, channels=channels)


@router.post("/research/{run_id}/suggest", response_model=ResearchItem)
async def suggest_research(run_id: uuid.UUID, body: ResearchSuggestIn, session: DbSession, actor: access.Researcher) -> ResearchItem:
    """Suggest a keyword set from the stored Search Console queries (impressions and clicks only). Reads rows already synced; no tool is called."""
    run, _ = await research.slot(session, run_id)
    await research.suggest(session, run, actor.user_id, utc_now_naive(), min_impressions=body.min_impressions, count=body.suggestions, topic=body.topic)
    await session.commit()
    return await _item(session, run_id)


@router.put("/research/{run_id}/keywords", response_model=ResearchItem)
async def edit_research(run_id: uuid.UUID, body: ResearchKeywordsIn, session: DbSession, _: access.Researcher) -> ResearchItem:
    run, _seq = await research.slot(session, run_id)
    await research.edit(session, run, body.keywords, utc_now_naive())
    await session.commit()
    return await _item(session, run_id)


@router.post("/research/{run_id}/approve", response_model=ResearchItem)
async def approve_research(run_id: uuid.UUID, session: DbSession, actor: access.Researcher) -> ResearchItem:
    run, _seq = await research.slot(session, run_id)
    await research.decide(session, run, actor.user_id, utc_now_naive(), approve=True)
    await session.commit()
    return await _item(session, run_id)


@router.post("/research/{run_id}/reject", response_model=ResearchItem)
async def reject_research(run_id: uuid.UUID, session: DbSession, actor: access.Researcher) -> ResearchItem:
    run, _seq = await research.slot(session, run_id)
    await research.decide(session, run, actor.user_id, utc_now_naive(), approve=False)
    await session.commit()
    return await _item(session, run_id)
