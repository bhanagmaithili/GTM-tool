"""Marketing briefs (/marketing/briefs) and the content calendar (/marketing/calendar)."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from gtm.modules.marketing_briefs import calendar, service
from gtm.modules.marketing_briefs.schemas import MarketingBrief, MarketingBriefList, MarketingBriefTask, MarketingBriefUpdate, MarketingBriefWrite, MarketingCalendar
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/marketing", tags=["marketing-briefs"])


@router.post("/briefs", response_model=MarketingBrief, status_code=201)
async def create_marketing_brief(body: MarketingBriefWrite, session: DbSession, actor: CurrentActor) -> MarketingBrief:
    """Add a brief. Give asset_kind to make a draft asset record that the brief points at."""
    return await service.create(session, actor, body)


@router.get("/briefs", response_model=MarketingBriefList)
async def list_marketing_briefs(session: DbSession, actor: CurrentActor, status: Annotated[str | None, Query(description="Only this status.")] = None) -> MarketingBriefList:
    return await service.listing(session, actor, status)


@router.get("/briefs/{brief_id}", response_model=MarketingBrief)
async def get_marketing_brief(brief_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingBrief:
    return await service.detail(session, actor, brief_id)


@router.patch("/briefs/{brief_id}", response_model=MarketingBrief)
async def update_marketing_brief(brief_id: uuid.UUID, body: MarketingBriefUpdate, session: DbSession, actor: CurrentActor) -> MarketingBrief:
    return await service.update(session, actor, brief_id, body)


@router.post("/briefs/{brief_id}/task", response_model=MarketingBriefTask, status_code=201)
async def make_marketing_brief_task(brief_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MarketingBriefTask:
    """Turn the brief into a Marketing task (owner, due date, program and channel carried over). Once per brief."""
    return await service.make_task(session, actor, brief_id)


@router.get("/calendar", response_model=MarketingCalendar)
async def get_marketing_calendar(session: DbSession, actor: CurrentActor, start: date, end: date) -> MarketingCalendar:
    """Briefs, planned assets and posted assets between two dates (at most 400 days)."""
    return await calendar.build(session, actor, start, end)
