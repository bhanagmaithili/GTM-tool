"""Settings → Events, the sweep button and the Account page's Events panel."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events import approval_api, brief, fireside_api, deliverables_api, finance_api, fit_research_api, followup_api, foundation_api, invite_funnel_api, results_api, service, spend_api, spend_lines_api, sweeps
from gtm.modules.events.schemas import AccountEvent, EventChange, EventCreate, EventSettingsChange, EventsOverview, Participant, SweepStarted
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.config import get_settings
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/events", tags=["events"])
router.include_router(finance_api.router)  # first: GET /events/approvals must not be read as /events/{event_id}
router.include_router(spend_api.router)  # before /{event_id}
router.include_router(deliverables_api.router)  # before /{event_id}
router.include_router(fit_research_api.router)  # before /{event_id}: /intake/suggested is not an event id
router.include_router(spend_lines_api.router)
router.include_router(results_api.router)
router.include_router(invite_funnel_api.router)
router.include_router(fireside_api.router)
router.include_router(approval_api.router)
router.include_router(foundation_api.router)
router.include_router(followup_api.router)


def _require_edit(actor: Actor) -> None:
    if not (actor.can("manage_sourcing") or actor.can("manage_events")):
        raise Forbidden("Working on events isn't part of your role.")


def _require_set_up(actor: Actor) -> None:
    if not actor.can("manage_sourcing"):
        raise Forbidden("Setting up events isn't part of your role.")


async def _overview(session: DbSession, actor: Actor) -> EventsOverview:
    settings = get_settings()
    return EventsOverview(
        can_edit=actor.can("manage_sourcing") or actor.can("manage_events"), weekly_enabled=sweeps.settings_of(await load_settings(session))["weekly_enabled"], schedule_allowed=settings.is_production or settings.sourcing_enable_nonprod_schedule,
        slot_ready=await sweeps.usable_slot(session) is not None, connected=await sweeps.usable_slot(session) is not None, items=await service.list_events(session),
    )  # fmt: skip


@router.get("", response_model=EventsOverview)
async def list_crm_events(session: DbSession, actor: CurrentActor) -> EventsOverview:
    """Every event, with what's been found. Anyone can read it: attendees open it from their pre-event alert."""
    return await _overview(session, actor)


@router.post("", response_model=EventsOverview, status_code=status.HTTP_201_CREATED)
async def create_crm_event(body: EventCreate, session: DbSession, actor: CurrentActor) -> EventsOverview:
    _require_edit(actor)
    await service.create(session, actor.user_id, body, utc_now_naive(), sweep=actor.can("manage_sourcing"))
    return await _overview(session, actor)


@router.put("/settings", response_model=EventsOverview)
async def save_event_settings(body: EventSettingsChange, session: DbSession, actor: CurrentActor) -> EventsOverview:
    _require_set_up(actor)
    await service.save_settings(session, actor.user_id, body.weekly_enabled, utc_now_naive())
    return await _overview(session, actor)


@router.patch("/{event_id}", response_model=EventsOverview)
async def update_crm_event(event_id: uuid.UUID, body: EventChange, session: DbSession, actor: CurrentActor) -> EventsOverview:
    _require_edit(actor)
    await service.change(session, event_id, body, utc_now_naive())
    return await _overview(session, actor)


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_crm_event(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _require_set_up(actor)
    await service.delete(session, event_id)


@router.post("/{event_id}/sweep", response_model=SweepStarted, status_code=status.HTTP_202_ACCEPTED)
async def sweep_crm_event(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SweepStarted:
    """Look for this event's participants now. It starts within a minute, whatever the schedule says."""
    _require_set_up(actor)
    run = await service.sweep_now(session, actor.user_id, event_id, utc_now_naive())
    return SweepStarted(run_id=run.id)


@router.get("/{event_id}/participants", response_model=list[Participant])
async def list_event_participants(event_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> list[Participant]:
    return await brief.participants(session, event_id)


@router.post("/participations/{participation_id}/confirm", status_code=status.HTTP_204_NO_CONTENT)
async def confirm_event_participation(participation_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _require_set_up(actor)
    await service.confirm(session, participation_id, utc_now_naive())


@router.post("/participations/{participation_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
async def reject_event_participation(participation_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    _require_set_up(actor)
    await service.reject(session, participation_id)


@router.get("/accounts/{account_id}", response_model=list[AccountEvent])
async def list_account_events(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> list[AccountEvent]:
    """The Account page's Events panel: this company's current and past participation."""
    if await session.get(AccountRecord, account_id) is None:
        raise NotFound("That account doesn't exist.")
    return await brief.for_account(session, account_id, utc_now_naive().date())
