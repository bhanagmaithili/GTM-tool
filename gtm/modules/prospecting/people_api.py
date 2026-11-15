from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends

from gtm.modules.prospecting import people, phones
from gtm.modules.prospecting.people_sources import PeopleSource, get_people_source
from gtm.modules.prospecting.schemas import (
    AddPeopleRequest,
    AddPeopleResult,
    BulkEnrichResult,
    BulkProspectEnrichRequest,
    EnrichmentRunRead,
    PeopleSearchRequest,
    PeopleSearchResult,
    PhoneLookup,
    PhoneLookupsRequest,
    PhoneNotFound,
)
from gtm.modules.prospecting.service import run_read
from gtm.platform import view_as
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import BackgroundSessions, DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/prospecting", tags=["prospecting"])

Source = Annotated[PeopleSource, Depends(get_people_source)]


async def people_finder(actor: CurrentActor) -> Actor:
    """Finding people is rep work: AEs, SDRs and admins. Revealing a person spends a provider credit."""
    if not (actor.is_admin or actor.role in ("ae", "sdr")):
        raise Forbidden("Finding people is for AEs, SDRs and admins.")
    return actor


Finder = Annotated[Actor, Depends(people_finder)]


@router.post("/people/search", response_model=PeopleSearchResult)
async def search_people(request: PeopleSearchRequest, session: DbSession, _actor: Finder, source: Source):
    """People at an account, by title, seniority and location. Free: names stay masked until added."""
    return await people.search_people(session, source, request)


@router.post("/people", response_model=AddPeopleResult, status_code=201)
async def add_people(request: AddPeopleRequest, session: DbSession, actor: Finder, source: Source) -> AddPeopleResult:
    """Add found people as prospects on the account, with their work email and LinkedIn."""
    return await people.add_people(session, actor, source, request)


@router.post("/prospects/{prospect_id}/enrichment-runs", response_model=EnrichmentRunRead, status_code=202)
async def enrich_prospect(
    prospect_id: uuid.UUID,
    session: DbSession,
    actor: CurrentActor,
    source: Source,
    background: BackgroundTasks,
    sessions: BackgroundSessions,
) -> EnrichmentRunRead:
    """Find the prospect's work email, phone, title and LinkedIn; manual edits are never overwritten."""
    view_as.admin_only(actor, view_as.RE_ENRICH_ADMINS)  # Admins only, and an admin viewing as a rep (15 Nov).
    run, new = await people.queue_prospect_enrichment(session, actor, prospect_id, source)
    if new:
        background.add_task(people.run_prospect_enrichment, sessions, run.id, source)
    return run_read(run)


@router.get("/prospects/{prospect_id}/enrichment-runs", response_model=list[EnrichmentRunRead])
async def list_prospect_enrichment_runs(prospect_id: uuid.UUID, session: DbSession, _actor: CurrentActor):
    return await people.latest_prospect_runs(session, prospect_id)


@router.post("/prospect-enrichment-runs", response_model=BulkEnrichResult, status_code=202)
async def enrich_prospects(
    request: BulkProspectEnrichRequest,
    session: DbSession,
    actor: CurrentActor,
    source: Source,
    background: BackgroundTasks,
    sessions: BackgroundSessions,
) -> BulkEnrichResult:
    """Enrich a selection: every prospect you may edit that isn't already enriching."""
    view_as.admin_only(actor, view_as.RE_ENRICH_ADMINS)  # Admins only, and an admin viewing as a rep (15 Nov).
    runs, skipped = await people.queue_bulk_prospect_enrichment(session, actor, request.prospect_ids, source)
    if runs:
        background.add_task(people.run_prospect_batch, sessions, [run.id for run in runs], source)
    return BulkEnrichResult(queued=len(runs), skipped=skipped, run_ids=[run.id for run in runs])


@router.post("/phone-lookups", response_model=list[PhoneLookup])
async def phone_lookups(request: PhoneLookupsRequest, session: DbSession, _actor: CurrentActor) -> list[PhoneLookup]:
    """For the people a call queue skips for having no number: whether each was looked up, and what came of it. Reads only."""
    return await phones.lookups(session, request.prospect_ids)


@router.get("/phone-not-found", response_model=list[PhoneNotFound])
async def phone_not_found(session: DbSession, actor: CurrentActor) -> list[PhoneNotFound]:
    """The Phone number not found queue: everyone whose last lookup found no number. Admins and the Head of Sales."""
    return await phones.not_found(session, actor)
