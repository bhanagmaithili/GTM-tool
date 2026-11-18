"""GET/POST /events/{id}/accounts/new-companies: the reviewed batch that sends unmatched event companies to the sourcing review queue, tagged with the event (E47-3)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query

from gtm.modules.events import accounts_new_companies as batch
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter()


def _may(actor: Actor) -> None:
    if not actor.can("make_event_accounts"):
        raise Forbidden("Sending an event's companies to review isn't part of your role.")


@router.get("/{event_id}/accounts/new-companies", response_model=batch.NewCompanies)
async def preview_new_event_companies(
    event_id: uuid.UUID, session: DbSession, actor: CurrentActor
) -> batch.NewCompanies:
    """Every approved company on the list that no account matches, and whose review queue it would go to. Reads only."""
    _may(actor)
    return await batch.preview(session, event_id)


@router.post("/{event_id}/accounts/new-companies", response_model=batch.NewCompaniesDone)
async def create_new_event_companies(
    event_id: uuid.UUID,
    session: DbSession,
    actor: CurrentActor,
    expected: int = Query(ge=0, description="How many companies the preview said it would make."),
) -> batch.NewCompaniesDone:
    """Send those companies to the review queue, tagged with the event: no account, owner or rotation turn yet. Refused if the list is not the one that was previewed. Nothing is sent."""
    _may(actor)
    return await batch.create(session, event_id, expected)
