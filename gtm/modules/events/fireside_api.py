"""Fireside events: /events/{event_id}/fireside/champions, /signups and /signup-form. Marketing reads; the people who edit events set the sign-up form. Nothing is sent."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.events import accounts_service as service
from gtm.modules.events import fireside
from gtm.modules.events.fireside_schemas import EventSignup, EventSignups, FiresideChampions, SignupFormBody
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/{event_id}/fireside")


def _may_read(actor: Actor) -> None:
    if not (actor.can("marketing_workspace") or actor.can("manage_events")):
        raise Forbidden("Fireside lists are for the Marketing and Events teams.")


async def _signups(session: DbSession, event_id: uuid.UUID) -> EventSignups:
    rows = await fireside.signups(session, event_id)
    return EventSignups(event_id=event_id, form_key=await fireside.form_of(session, event_id), signups=[EventSignup.model_validate(r, from_attributes=True) for r in rows])


@router.get("/champions", response_model=FiresideChampions)
async def fireside_champions(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> FiresideChampions:
    """Who to invite: customers with a granted permission and Tier 1 accounts, with the people marked champion. Read only."""
    _may_read(actor)
    await service.event_of(session, event_id)
    return await fireside.champions(session, event_id)


@router.get("/signups", response_model=EventSignups)
async def fireside_signups(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EventSignups:
    _may_read(actor)
    await service.event_of(session, event_id)
    return await _signups(session, event_id)


@router.put("/signup-form", response_model=EventSignups)
async def set_signup_form(event_id: uuid.UUID, body: SignupFormBody, session: DbSession, actor: CurrentActor) -> EventSignups:
    """Choose which website form registers people on this event (null clears it)."""
    if not (actor.can("manage_events") or actor.can("manage_sourcing")):
        raise Forbidden("Setting an event's sign-up form isn't part of your role.")
    await service.event_of(session, event_id)
    await fireside.set_form(session, event_id, body.form_key)
    await session.commit()
    return await _signups(session, event_id)
