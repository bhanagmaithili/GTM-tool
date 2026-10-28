from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from gtm.modules.prospects import commands, service
from gtm.modules.prospects.repo import ProspectFilters
from gtm.modules.prospects.schemas import (
    ProspectDetail,
    ProspectListItem,
    ProspectOptions,
    ProspectPatch,
    ProspectSort,
    ProspectSummary,
)
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.scope import book_of
from gtm.platform.pagination import Page, Paging
from gtm.platform.schemas import HistoryEntry

router = APIRouter(prefix="/prospects", tags=["prospects"])

Many = Annotated[list[str], Query()]


def prospect_filters(
    actor: CurrentActor,
    q: str | None = None,
    mine: bool = False,
    owner: Many = [],
    ae: Many = [],
    sdr: Many = [],
    status: Many = [],
    account_status: Many = [],
    persona: Many = [],
    sequence: Many = [],
    call: Many = [],
    linkedin: Many = [],
    email: Many = [],
    event: Many = [],
    account_id: uuid.UUID | None = None,
    origin: Literal["marketing", "all"] | None = None,
    followup: Literal["today", "overdue", "week"] | None = None,
    calls: Literal["never", "3plus"] | None = None,
    meetings_booked: bool = False,
    emails_opened: bool = False,
    tz: Annotated[str, Query(max_length=64, description="Your time zone, for 'today' and 'overdue'.")] = "UTC",
) -> ProspectFilters:
    """Search ignores "mine": a rep can find any prospect before claiming it."""
    return ProspectFilters(
        q=q,
        mine_for=actor.user_id if mine else None,
        book=book_of(actor),
        owner_ids=tuple(owner),
        ae_ids=tuple(ae),
        sdr_ids=tuple(sdr),
        statuses=tuple(status),
        account_statuses=tuple(account_status),
        personas=tuple(persona),
        sequence_statuses=tuple(sequence),
        call_outcomes=tuple(call),
        linkedin_statuses=tuple(linkedin),
        email_states=tuple(email),
        events=tuple(event),
        account_id=account_id,
        origin=origin,
        followup=followup,
        calls=calls,
        meetings_booked=meetings_booked,
        emails_opened=emails_opened,
        tz=tz,
    )


Filters = Annotated[ProspectFilters, Depends(prospect_filters)]


async def editable_prospect(prospect_id: uuid.UUID, actor: CurrentActor, session: DbSession) -> Actor:
    await service.ensure_can_edit(session, actor, prospect_id)
    return actor


@router.get("", response_model=Page[ProspectListItem])
async def list_prospects(session: DbSession, filters: Filters, paging: Paging, sort: ProspectSort = "recent"):
    """Everyone on the team sees every prospect; automated noise and parked accounts' prospects are left out."""
    return await service.list_prospects(session, filters, sort, paging)


@router.get("/summary", response_model=ProspectSummary)
async def get_prospect_summary(session: DbSession, filters: Filters) -> ProspectSummary:
    return await service.summarize(session, filters)


@router.get("/options", response_model=ProspectOptions)
async def get_prospect_options(session: DbSession, _actor: CurrentActor) -> ProspectOptions:
    return await service.get_options(session)


@router.get("/{prospect_id}", response_model=ProspectDetail)
async def get_prospect(prospect_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> ProspectDetail:
    return await service.get_prospect(session, prospect_id)


@router.patch("/{prospect_id}", response_model=ProspectDetail)
async def update_prospect(
    prospect_id: uuid.UUID,
    patch: ProspectPatch,
    session: DbSession,
    actor: Annotated[Actor, Depends(editable_prospect)],
) -> ProspectDetail:
    return await commands.update_prospect(session, actor, prospect_id, patch)


@router.get("/{prospect_id}/history", response_model=list[HistoryEntry])
async def get_prospect_history(prospect_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> list[HistoryEntry]:
    await service.load(session, prospect_id)
    return await service.get_history(session, prospect_id)
