"""The ABM tier and Tier 1 hunt list: /marketing/abm. Marketing roles and admins (the check is in the service)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response

from gtm.modules.marketing_abm import service
from gtm.modules.marketing_abm.schemas import Exclusion, HuntList, LogLine, SetupResult, TierChange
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
