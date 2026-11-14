"""The Weekly Sales Review: for Rakesh and John (the view_sales_review right: the CEO, the developers and the Head of Sales, not other admins)."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from gtm.modules.salesreview import service
from gtm.modules.salesreview.schemas import Review
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.identity import LEADERS_ONLY

router = APIRouter(prefix="/sales-review", tags=["sales-review"])
Tab = Literal["weekly", "monthly"]


async def reviewer(actor: CurrentActor) -> Actor:
    if actor.role not in LEADERS_ONLY["view_sales_review"]:
        raise Forbidden("The weekly sales review is for Rakesh and John for now.")
    return actor


Reviewer = Annotated[Actor, Depends(reviewer)]


class WindowChoice(BaseModel):
    kind: str


@router.get("/{tab}", response_model=Review)
async def get_review(tab: Tab, session: DbSession, actor: Reviewer, window: Annotated[str | None, Query(description="One of the tab's windows; the one this person picked last when left out.")] = None) -> Review:
    """The review for a window: each rep's targets, the deals most likely to close, the rest of the pipeline per AE and the speed through it."""
    return await service.review(session, actor.user_id, tab, window)


@router.put("/{tab}/window", response_model=WindowChoice)
async def remember_window(tab: Tab, body: WindowChoice, session: DbSession, actor: Reviewer) -> WindowChoice:
    """Remember this person's window choice for the tab."""
    if body.kind in service.options_for(tab):
        await service.remember(session, actor.user_id, tab, body.kind)
    return WindowChoice(kind=await service.remembered(session, actor.user_id, tab))
