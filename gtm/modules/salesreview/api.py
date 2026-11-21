"""The Weekly Sales Review: for Rakesh and John (the view_sales_review right: the CEO, the developers and the Head of Sales, not other admins)."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from gtm.modules.salesreview import actions, service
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
async def get_review(tab: Tab, session: DbSession, actor: Reviewer, window: Annotated[str | None, Query(description="One of the tab's windows; the one this person picked last when left out.")] = None, tz: Annotated[str | None, Query(max_length=64, description="The viewer's own time zone (the browser's); the days are counted in it. The workspace's when left out or unknown.")] = None) -> Review:
    """The review for a window: each rep's targets, the deals most likely to close, the rest of the pipeline per AE and the speed through it."""
    return await service.review(session, actor.user_id, tab, window, tz)


@router.put("/{tab}/window", response_model=WindowChoice)
async def remember_window(tab: Tab, body: WindowChoice, session: DbSession, actor: Reviewer) -> WindowChoice:
    """Remember this person's window choice for the tab."""
    if body.kind in service.options_for(tab):
        await service.remember(session, actor.user_id, tab, body.kind)
    return WindowChoice(kind=await service.remembered(session, actor.user_id, tab))


class StartReview(BaseModel):
    note_id: uuid.UUID | None = None
    pasted: str | None = None
    title: str | None = None
    blank: bool = False


class NewItem(BaseModel):
    text: str
    owner_user_id: uuid.UUID | None = None
    due_on: date | None = None


class Usual(BaseModel):
    note_id: uuid.UUID | None = None


class Decision(BaseModel):
    status: Literal["approved", "denied"]
    owner_user_id: uuid.UUID | None = None
    text: str | None = None


@router.get("/notes/recent", response_model=list[actions.NoteChoice])
async def get_review_notes(session: DbSession, actor: Reviewer) -> list[actions.NoteChoice]:
    """The notes of the last two weeks to pick the review meeting from: ones with no meeting first, a call a client joined last."""
    return await actions.candidates(session, actor)


@router.post("/sessions", response_model=actions.SessionView)
async def start_review(body: StartReview, session: DbSession, actor: Reviewer) -> actions.SessionView:
    """Read the action items out of a note, or notes pasted here, as suggestions. Nobody is told and no task is made until each is approved."""
    return await actions.start(session, actor, note_id=body.note_id, pasted=body.pasted, title=body.title, blank=body.blank)


@router.put("/notes/usual")
async def remember_usual_meeting(body: Usual, session: DbSession, actor: Reviewer) -> dict[str, bool]:
    """"Use meetings like this every week": remember the picked note's title so next week's matching note is on top; no note forgets it. Nothing runs by itself."""
    return {"usual": await actions.remember_usual(session, actor, body.note_id)}


@router.get("/reviews/past", response_model=list[actions.PastReview])
async def past_reviews(session: DbSession, actor: Reviewer) -> list[actions.PastReview]:
    """The reviews taken so far, newest first, to reopen one and add to it."""
    return await actions.past(session)


@router.post("/sessions/{session_id}/items", response_model=actions.ItemView)
async def add_item(session_id: uuid.UUID, body: NewItem, session: DbSession, actor: Reviewer) -> actions.ItemView:
    """Add an action item by hand: with an owner it is approved at once (task and bell); without, it waits as "no owner yet" and nothing is sent."""
    return await actions.add(session, actor, session_id, text=body.text, owner_user_id=body.owner_user_id, due_on=body.due_on)


@router.get("/sessions/{session_id}", response_model=actions.SessionView)
async def get_review_session(session_id: uuid.UUID, session: DbSession, actor: Reviewer) -> actions.SessionView:
    return await actions.get(session, session_id)


@router.put("/items/{item_id}", response_model=actions.ItemView)
async def decide_item(item_id: uuid.UUID, body: Decision, session: DbSession, actor: Reviewer) -> actions.ItemView:
    """Approve an action (for the person it names, or whoever you pick) or deny it. Approving puts a task on that person's My Day and rings their bell."""
    return await actions.decide(session, actor, item_id, status=body.status, owner_user_id=body.owner_user_id, text=body.text)
