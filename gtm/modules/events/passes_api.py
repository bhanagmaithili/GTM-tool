"""Event passes: the nomination, the approval chain, and Marketing's two steps. Switches nothing on and sends nothing."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from gtm.modules.events import accounts_fit as fit
from gtm.modules.events import accounts_service as service
from gtm.modules.events import passes, passes_suggest
from gtm.modules.events.accounts_api import CAPABILITY
from gtm.modules.events.accounts_schemas import SlotRunStarted
from gtm.modules.events.passes_schemas import PassList, PassNominate, PassesIncluded, PassStep
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/events", tags=["event passes"])


def _may_edit(actor: Actor) -> None:
    if not actor.can(CAPABILITY):
        raise Forbidden("Event passes aren't part of your role.")


def _may_nominate(actor: Actor) -> None:
    if not (actor.can(CAPABILITY) or actor.can("work_event_leads")):
        raise Forbidden("Nominating a pass isn't part of your role.")


@router.get("/{event_id}/passes", response_model=PassList)
async def list_event_passes(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> PassList:
    return await passes.listing(session, actor, event_id)


@router.put("/{event_id}/passes/included", response_model=PassList)
async def set_event_passes_included(event_id: uuid.UUID, body: PassesIncluded, session: DbSession, actor: CurrentActor) -> PassList:
    if not (actor.can("manage_sourcing") or actor.can("manage_events")):
        raise Forbidden("Setting the passes in the package isn't part of your role.")
    await passes.set_included(session, event_id, body.passes_included, actor.user_id)
    return await passes.listing(session, actor, event_id)


@router.post("/{event_id}/passes", response_model=PassList, status_code=status.HTTP_201_CREATED)
async def nominate_event_pass(event_id: uuid.UUID, body: PassNominate, session: DbSession, actor: CurrentActor) -> PassList:
    """Sales nominates a person: from the event's accounts, or any existing prospect."""
    _may_nominate(actor)
    await passes.nominate(session, event_id, actor.user_id, body)
    return await passes.listing(session, actor, event_id)


@router.post("/{event_id}/passes/{pass_id}/approve", response_model=PassList)
async def approve_event_pass(event_id: uuid.UUID, pass_id: uuid.UUID, body: PassStep, session: DbSession, actor: CurrentActor) -> PassList:
    """The next approver in the chain. The last approval makes Marketing's task to arrange the ticket."""
    await passes.approve(session, actor, event_id, pass_id, body.note)
    return await passes.listing(session, actor, event_id)


@router.post("/{event_id}/passes/{pass_id}/arranged", response_model=PassList)
async def arrange_event_pass(event_id: uuid.UUID, pass_id: uuid.UUID, body: PassStep, session: DbSession, actor: CurrentActor) -> PassList:
    _may_edit(actor)
    await passes.marketing_step(session, actor, event_id, pass_id, "arranged", body.note)
    return await passes.listing(session, actor, event_id)


@router.post("/{event_id}/passes/{pass_id}/confirmed", response_model=PassList)
async def confirm_event_pass(event_id: uuid.UUID, pass_id: uuid.UUID, body: PassStep, session: DbSession, actor: CurrentActor) -> PassList:
    _may_edit(actor)
    await passes.marketing_step(session, actor, event_id, pass_id, "confirmed_attending", body.note)
    return await passes.listing(session, actor, event_id)


@router.post("/{event_id}/passes/{pass_id}/decline", response_model=PassList)
async def decline_event_pass(event_id: uuid.UUID, pass_id: uuid.UUID, body: PassStep, session: DbSession, actor: CurrentActor) -> PassList:
    await passes.decline(session, actor, event_id, pass_id, body.note)
    return await passes.listing(session, actor, event_id)


@router.post("/{event_id}/passes/suggest", response_model=SlotRunStarted, status_code=status.HTTP_202_ACCEPTED)
async def suggest_event_passes(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SlotRunStarted:
    """Ask Studio who might get a pass. Off until the events.pass_suggestions slot is set up. The answer only shows; nobody is nominated by it."""
    if not actor.can("manage_sourcing"):
        raise Forbidden("Starting a Studio run isn't part of your role.")
    run = await fit.queue(session, await service.event_of(session, event_id), passes_suggest.SLOT, utc_now_naive(), started_by=actor.user_id)
    await session.commit()
    return SlotRunStarted(run_id=run.id)
