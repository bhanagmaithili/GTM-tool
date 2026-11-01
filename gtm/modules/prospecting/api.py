from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.prospecting import service
from gtm.modules.prospecting.schemas import EnrichmentRunRead
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Gone

router = APIRouter(prefix="/prospecting", tags=["prospecting"])

MOVED = "Finding and enriching companies moved to the agents: Sourcing 1 finds and qualifies accounts, and Prospecting 1 finds their people."


@router.post("/companies/search", include_in_schema=False)
@router.post("/companies", include_in_schema=False)
@router.post("/accounts/{account_id}/enrichment-runs", include_in_schema=False)
@router.post("/enrichment-runs", include_in_schema=False)
async def company_lookups_moved(_actor: CurrentActor) -> None:
    """Retired. An explicit 410, so a tab left open gets a clear message and spends no Apollo credit."""
    raise Gone(MOVED)


@router.get("/accounts/{account_id}/enrichment-runs", response_model=list[EnrichmentRunRead])
async def list_enrichment_runs(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor):
    return await service.latest_runs(session, account_id)


@router.get("/enrichment-runs/{run_id}", response_model=EnrichmentRunRead)
async def get_enrichment_run(run_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> EnrichmentRunRead:
    return await service.get_run(session, run_id)
