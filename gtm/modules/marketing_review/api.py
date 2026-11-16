"""The Weekly and Monthly Channel Review (G9 Learn): for marketing admins in the Marketing workspace. Looking writes nothing; notes and action items are saved by hand."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.modules.marketing_review import recurring, service, sessions
from gtm.modules.marketing_review.schemas import ItemView, PastReview, Review
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/marketing/review", tags=["marketing-review"])
Tab = Literal["weekly", "monthly"]
Which = Literal["this", "last"]


class Notes(BaseModel):
    notes: str


class NewItem(BaseModel):
    text: str
    channel: str | None = None
    owner_user_id: uuid.UUID | None = None
    due_on: date | None = None


@router.get("/past", response_model=list[PastReview])
async def past_reviews(session: DbSession, actor: MarketingAdmin) -> list[PastReview]:
    """The reviews that have notes or action items, newest first."""
    return await sessions.past(session)


@router.post("/start", response_model=recurring.Started)
async def start_reviews(session: DbSession, actor: MarketingAdmin) -> recurring.Started:
    """Start the Friday weekly review and the monthly cadence review as repeating tasks for each channel owner. Only when pressed, one open task per owner and rhythm."""
    return await recurring.start(session, actor)


@router.get("/{tab}", response_model=Review)
async def get_review(tab: Tab, session: DbSession, actor: MarketingAdmin, which: Which = Query("this", description="This week or month, or the last one.")) -> Review:
    """Per channel owner: results against target with as-of, open audit findings, pieces posted, overdue tasks; the intelligence sections say "Not available yet" until they exist."""
    return await service.build(session, tab, which)


@router.put("/{tab}/notes")
async def save_notes(tab: Tab, body: Notes, session: DbSession, actor: MarketingAdmin, which: Which = "this") -> dict[str, bool]:
    """Save the Review notes box for the period."""
    start, _ = service.window(tab, which, utc_now_naive().date())
    return {"saved": await sessions.save_notes(session, actor, tab, start.date(), body.notes)}


@router.post("/{tab}/items", response_model=ItemView)
async def add_item(tab: Tab, body: NewItem, session: DbSession, actor: MarketingAdmin, which: Which = "this") -> ItemView:
    """An action item for a channel owner: with an owner it is their task and bell at once; with none it waits and nothing is sent."""
    start, _ = service.window(tab, which, utc_now_naive().date())
    return await sessions.add_item(session, actor, tab, start.date(), text=body.text, channel=body.channel, owner_user_id=body.owner_user_id, due_on=body.due_on)
