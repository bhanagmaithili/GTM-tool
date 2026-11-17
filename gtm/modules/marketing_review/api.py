"""The Weekly and Monthly Channel Review (G9 Learn). Marketing admins see every channel owner and write notes and action items; a channel owner (the marketing team) opens the review their task links to,
read-only and only their own channels. Looking writes nothing; notes and action items are saved by hand."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from gtm.modules.marketing_assets.service import require_marketing
from gtm.modules.marketing_plan.access import MarketingAdmin, is_marketing_admin
from gtm.modules.marketing_review import recurring, service, sessions
from gtm.modules.marketing_review.schemas import MarketingReviewItem, MarketingPastReview, MarketingReviewAnswer
from gtm.platform import workspace
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/marketing/review", tags=["marketing-review"])
Tab = Literal["weekly", "monthly"]


async def marketing_member(session: DbSession, actor: CurrentActor) -> Actor:
    """Marketing admins, and the marketing team: a channel owner opens the review their task links to."""
    require_marketing(actor)
    if workspace.current(session) != workspace.MARKETING:
        raise Forbidden("The channel review is in the Marketing workspace.")
    return actor


MarketingMember = Annotated[Actor, Depends(marketing_member)]
Which = Literal["this", "last"]


class Notes(BaseModel):
    notes: str


class MarketingReviewNewItem(BaseModel):
    text: str
    channel: str | None = None
    owner_user_id: uuid.UUID | None = None
    due_on: date | None = None


@router.get("/past", response_model=list[MarketingPastReview])
async def marketing_past_reviews(session: DbSession, actor: MarketingAdmin) -> list[MarketingPastReview]:
    """The reviews that have notes or action items, newest first."""
    return await sessions.past(session)


@router.post("/start", response_model=recurring.MarketingReviewStarted)
async def start_reviews(session: DbSession, actor: MarketingAdmin) -> recurring.MarketingReviewStarted:
    """Start the Friday weekly review and the monthly cadence review as repeating tasks for each channel owner. Only when pressed, one open task per owner and rhythm."""
    return await recurring.start(session, actor)


@router.get("/{tab}", response_model=MarketingReviewAnswer)
async def get_marketing_review(tab: Tab, session: DbSession, actor: MarketingMember, which: Which = Query("this", description="This week or month, or the last one.")) -> MarketingReviewAnswer:
    """Per channel owner: results against target with as-of, open audit findings, pieces posted, overdue tasks; the intelligence sections say "Not available yet" until they exist.
    A channel owner who is not a marketing admin sees only their own channels, and the notes and the action items assigned to them, read-only (``can_edit`` is false)."""
    review = await service.build(session, tab, which)
    if is_marketing_admin(actor):
        return review
    review.owners = [o for o in review.owners if o.owner is not None and o.owner.id == actor.user_id]
    review.items = [i for i in review.items if i.owner_user_id == actor.user_id]
    review.notes, review.can_edit = "", False
    return review


@router.put("/{tab}/notes")
async def save_notes(tab: Tab, body: Notes, session: DbSession, actor: MarketingAdmin, which: Which = "this") -> dict[str, bool]:
    """Save the Review notes box for the period."""
    start, _ = service.window(tab, which, utc_now_naive().date())
    return {"saved": await sessions.save_notes(session, actor, tab, start.date(), body.notes)}


@router.post("/{tab}/items", response_model=MarketingReviewItem)
async def add_marketing_review_item(tab: Tab, body: MarketingReviewNewItem, session: DbSession, actor: MarketingAdmin, which: Which = "this") -> MarketingReviewItem:
    """An action item for a channel owner: with an owner it is their task and bell at once; with none it waits and nothing is sent."""
    start, _ = service.window(tab, which, utc_now_naive().date())
    return await sessions.add_item(session, actor, tab, start.date(), text=body.text, channel=body.channel, owner_user_id=body.owner_user_id, due_on=body.due_on)
