"""A campaign's People tab: counts of people missing a phone or LinkedIn, and the admin's Re-enrich."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, status

from gtm.modules.prospect_runs import re_enrich
from gtm.modules.prospect_runs.re_enrich_schemas import MissingData, ReEnrichBody, ReEnrichPlan, ReEnrichStarted, ReEnrichStatus
from gtm.platform.auth import CurrentActor, CurrentActorMayWriteWhileViewingAs
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/sequences", tags=["re-enrich"])


@router.get("/{sequence_id}/missing-data", response_model=MissingData)
async def get_missing_data(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MissingData:
    """How many people in the campaign have no phone and no LinkedIn address."""
    return await re_enrich.counts(session, actor, sequence_id)


@router.post("/{sequence_id}/re-enrich/plan", response_model=ReEnrichPlan)
async def plan_re_enrich(sequence_id: uuid.UUID, body: ReEnrichBody, session: DbSession, actor: CurrentActorMayWriteWhileViewingAs) -> ReEnrichPlan:
    """The confirm step: who would be looked up, the most Apollo could cost, and who is left out and why. Asks nothing."""
    return await re_enrich.plan(session, actor, sequence_id, body.fields, utc_now_naive(), body.try_again)


@router.post("/{sequence_id}/re-enrich", response_model=ReEnrichStarted, status_code=status.HTTP_202_ACCEPTED)
async def start_re_enrich(sequence_id: uuid.UUID, body: ReEnrichBody, session: DbSession, actor: CurrentActorMayWriteWhileViewingAs, background: BackgroundTasks) -> ReEnrichStarted:
    """Look the missing ones up again, in the background: MoltSets first, then Apollo for what is still blank. Admins only, including an admin viewing as a rep (booked to the admin)."""
    return await re_enrich.start(session, actor, sequence_id, body.fields, utc_now_naive(), background, body.try_again)


@router.get("/{sequence_id}/re-enrich", response_model=ReEnrichStatus)
async def get_re_enrich(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ReEnrichStatus:
    """The latest re-enrich here: running or not, and how many were found and are still missing."""
    return await re_enrich.status(session, actor, sequence_id, utc_now_naive())
