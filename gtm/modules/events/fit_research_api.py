"""F2/F3 routes: Run fit check, the fit summary, and the intake Studio's own event suggestions arrive through."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Header, HTTPException, status

from gtm.modules.events import accounts_service, fit_research
from gtm.modules.events.accounts_schemas import SlotRunStarted
from gtm.modules.events.fit_research_schemas import FitResearch, SuggestedEvent, SuggestedEventResult
from gtm.modules.sourcing import connection
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["event fit research"])


@router.post("/intake/suggested", response_model=SuggestedEventResult, include_in_schema=False)
async def intake_suggested_event(
    body: SuggestedEvent, session: DbSession, authorization: str | None = Header(default=None)
) -> SuggestedEventResult:
    """Studio's event suggestions: a Proposed event WITH its fit summary. Studio proves itself with the service token, like every other Studio result. A repeat makes no second event."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not await connection.token_ok(session, token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "A service token is required.")
    event, created, stored = await fit_research.intake(session, body, utc_now_naive())
    await session.commit()
    return SuggestedEventResult(event_id=event.id, created=created, fit_stored=stored)


@router.get("/{event_id}/fit-research", response_model=FitResearch)
async def get_event_fit_research(event_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> FitResearch:
    """The event's fit summary from the research agent, with the verdict, the gates, the evidence mix and the companies. Read only."""
    return await fit_research.view(session, await accounts_service.event_of(session, event_id))


@router.post("/{event_id}/fit-check/run", response_model=SlotRunStarted, status_code=status.HTTP_202_ACCEPTED)
async def run_event_fit_check(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SlotRunStarted:
    """Ask Studio to research the event. 409 while the events.fit_research slot is off or a check is already running. Nothing changes but the stored summary."""
    if not actor.can("manage_sourcing"):
        raise Forbidden("Starting a Studio run isn't part of your role.")
    run = await fit_research.queue(
        session, await accounts_service.event_of(session, event_id), utc_now_naive(), started_by=actor.user_id
    )
    await session.commit()
    return SlotRunStarted(run_id=run.id)
