from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends

from gtm.modules.accounts import service as accounts
from gtm.modules.prospecting import service
from gtm.modules.prospecting.schemas import (
    AddCompaniesRequest,
    AddCompaniesResult,
    BulkEnrichRequest,
    BulkEnrichResult,
    CompanySearchRequest,
    CompanySearchResult,
    EnrichmentRunRead,
    SourceInfo,
)
from gtm.modules.prospecting.sources import CompanySource, get_source
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import BackgroundSessions, DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/prospecting", tags=["prospecting"])

Source = Annotated[CompanySource, Depends(get_source)]


async def admin_only(actor: CurrentActor) -> Actor:
    # Adding accounts is admin-only today (manual add and bulk import), and
    # provider searches spend credits, so finding companies follows the same rule.
    if not actor.is_admin:
        raise Forbidden("Only admins can find and add companies for now.")
    return actor


Admin = Annotated[Actor, Depends(admin_only)]


@router.get("/source", response_model=SourceInfo)
async def get_prospecting_source(_actor: CurrentActor, source: Source) -> SourceInfo:
    return service.source_info(source)


@router.post("/companies/search", response_model=CompanySearchResult)
async def search_companies(
    request: CompanySearchRequest, session: DbSession, _actor: Admin, source: Source
) -> CompanySearchResult:
    return await service.search_companies(session, source, request)


@router.post("/companies", response_model=AddCompaniesResult, status_code=201)
async def add_companies(
    request: AddCompaniesRequest,
    session: DbSession,
    actor: Admin,
    source: Source,
    background: BackgroundTasks,
    sessions: BackgroundSessions,
) -> AddCompaniesResult:
    result = await service.add_companies(session, actor, source, request)
    for run_id in result.enrichment_run_ids:
        background.add_task(service.run_enrichment, sessions, run_id, source)
    return result


@router.post("/accounts/{account_id}/enrichment-runs", response_model=EnrichmentRunRead, status_code=202)
async def enrich_account(
    account_id: uuid.UUID,
    session: DbSession,
    actor: CurrentActor,
    source: Source,
    background: BackgroundTasks,
    sessions: BackgroundSessions,
) -> EnrichmentRunRead:
    await accounts.ensure_can_edit(session, actor, account_id)
    # While a run is under way, that run comes back instead of a second one.
    run, new = await service.start_account_enrichment(session, actor, account_id, source)
    if new:
        background.add_task(service.run_enrichment, sessions, run.id, source)
    return service.run_read(run)


@router.post("/enrichment-runs", response_model=BulkEnrichResult, status_code=202)
async def enrich_accounts(
    request: BulkEnrichRequest,
    session: DbSession,
    actor: CurrentActor,
    source: Source,
    background: BackgroundTasks,
    sessions: BackgroundSessions,
) -> BulkEnrichResult:
    """Enrich a selection: every account you may edit that isn't already enriching."""
    runs, skipped = await service.queue_bulk_enrichment(session, actor, request.account_ids, source)
    if runs:
        background.add_task(service.run_enrichment_batch, sessions, [run.id for run in runs], source)
    return BulkEnrichResult(queued=len(runs), skipped=skipped, run_ids=[run.id for run in runs])


@router.get("/accounts/{account_id}/enrichment-runs", response_model=list[EnrichmentRunRead])
async def list_enrichment_runs(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor):
    return await service.latest_runs(session, account_id)


@router.get("/enrichment-runs/{run_id}", response_model=EnrichmentRunRead)
async def get_enrichment_run(run_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> EnrichmentRunRead:
    return await service.get_run(session, run_id)
