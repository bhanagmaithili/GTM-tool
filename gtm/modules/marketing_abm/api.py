"""The ABM tier and Tier 1 hunt list: /marketing/abm. Marketing roles and admins (the check is in the service)."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Response

from gtm.modules.marketing_abm import proposal_service, report, service
from gtm.modules.marketing_abm.schemas import CoverageReport, Exclusion, HuntList, LogLine, ProposalDecision, ProposalList, ProposalRow, SetupResult, TierChange
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive
from gtm.platform.workspace import reads_sales_view

router = APIRouter(prefix="/marketing/abm", tags=["marketing-abm"])


# The reads show the Sales accounts and deals whatever workspace the page is in (W1); the writes are checked in the service.
@router.get("/hunt-list", response_model=HuntList, dependencies=[Depends(reads_sales_view)])
async def get_hunt_list(session: DbSession, actor: CurrentActor) -> HuntList:
    """The Tier 1 accounts with approval, what rules each out (shown greyed) and the latest change."""
    return await service.hunt_list(session, actor)


@router.get("/export", dependencies=[Depends(reads_sales_view)], response_class=Response, responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}})
async def export_hunt_list(session: DbSession, actor: CurrentActor) -> Response:
    """Export for LinkedIn: Tier 1 accounts that are not left out, as a company list. The run is logged."""
    content, _ = await service.export_linkedin(session, actor)
    return Response(content="﻿" + content, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="tier-1-linkedin-{utc_now_naive():%Y-%m-%d}.csv"'})


@router.get("/coverage", response_model=CoverageReport, dependencies=[Depends(reads_sales_view)])
async def get_coverage(session: DbSession, actor: CurrentActor, week: date | None = None) -> CoverageReport:
    """Weekly Tier 1 coverage: per account the week's touches, replies, meetings and intent signals. Read-only; `week` is any day in the week (Monday to Sunday)."""
    return await report.coverage(session, week)


@router.get("/coverage/export", dependencies=[Depends(reads_sales_view)], response_class=Response, responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}})
async def export_coverage(session: DbSession, actor: CurrentActor, week: date | None = None) -> Response:
    data = await report.coverage(session, week)
    return Response(content="\ufeff" + report.to_csv(data), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="tier-1-coverage-{data.week}.csv"'})


@router.get("/proposals", response_model=ProposalList, dependencies=[Depends(reads_sales_view)])
async def get_proposals(session: DbSession, actor: CurrentActor) -> ProposalList:
    """What Propose Tier 1 changes suggested and nobody has decided yet."""
    return await proposal_service.listing(session, actor)


@router.post("/proposals/run", response_model=ProposalList, status_code=202)
async def run_proposals(session: DbSession, actor: CurrentActor) -> ProposalList:
    """Ask Studio for keep, replace and add suggestions. Changes no tier; the suggestions wait for a decision."""
    return await proposal_service.run(session, actor)


@router.post("/proposals/{row_id}/decision", response_model=ProposalRow)
async def decide_proposal(row_id: uuid.UUID, body: ProposalDecision, session: DbSession, actor: CurrentActor) -> ProposalRow:
    """Approve (this sets the tier, with the reason in the tier log) or decline one suggestion."""
    return await proposal_service.decide(session, actor, row_id, body.approve)


@router.put("/{account_id}/tier", response_model=SetupResult)
async def set_account_tier(account_id: uuid.UUID, body: TierChange, session: DbSession, actor: CurrentActor) -> SetupResult:
    """Set (or clear) the account's ABM tier with a reason. A first Tier 1 also makes the setup tasks."""
    return await service.set_tier(session, actor, account_id, body.tier, body.reason)


@router.post("/{account_id}/approve", status_code=204)
async def approve_account(account_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await service.approve(session, actor, account_id)


@router.put("/{account_id}/exclusion", status_code=204)
async def set_exclusion(account_id: uuid.UUID, body: Exclusion, session: DbSession, actor: CurrentActor) -> None:
    await service.exclude(session, actor, account_id, body.reason)


@router.get("/{account_id}/log", dependencies=[Depends(reads_sales_view)], response_model=list[LogLine])
async def get_log(account_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> list[LogLine]:
    return await service.log_for(session, actor, account_id)
