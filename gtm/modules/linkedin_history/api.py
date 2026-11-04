"""Settings > Watchtower's LinkedIn history import (spec 48.3). Watchtower's own routes are under /api/v1/linkedin/history."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from gtm.modules.linkedin_history import runs, service
from gtm.modules.linkedin_history.schemas import HistoryOverview, HistoryRequest, HistorySwitch
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/linkedin-history", tags=["linkedin history"])


@router.get("", response_model=HistoryOverview)
async def linkedin_history(session: DbSession, actor: CurrentActor) -> HistoryOverview:
    return await service.overview(session, actor)


@router.put("/switch", response_model=HistoryOverview)
async def switch_linkedin_history(body: HistorySwitch, session: DbSession, actor: CurrentActor) -> HistoryOverview:
    if not actor.is_admin:
        raise Forbidden("Only an admin can switch LinkedIn history import on or off.")
    await runs.set_switch(session, actor.user_id, body.enabled, utc_now_naive())
    return await service.overview(session, actor)


@router.post("/reps/{user_id}/request", response_model=HistoryOverview)
async def request_linkedin_history(user_id: uuid.UUID, body: HistoryRequest, session: DbSession, actor: CurrentActor) -> HistoryOverview:
    """Watchtower starts it on its next check, in the rep's working hours."""
    service.may_request(actor, user_id)
    try:
        await runs.request(session, user_id, actor.user_id, utc_now_naive(), test=body.test)
    except runs.Refused as refused:
        raise Unprocessable(refused.detail) from refused
    return await service.overview(session, actor)


@router.delete("/reps/{user_id}/test-items", status_code=status.HTTP_204_NO_CONTENT)
async def clear_linkedin_history_tests(user_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await service.clear_tests(session, actor, user_id)


@router.post("/opt-outs/{prospect_id}/confirm", status_code=status.HTTP_204_NO_CONTENT)
async def confirm_linkedin_opt_out(prospect_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await service.review_opt_out(session, actor, prospect_id, confirm=True, now=utc_now_naive())


@router.post("/opt-outs/{prospect_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
async def dismiss_linkedin_opt_out(prospect_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await service.review_opt_out(session, actor, prospect_id, confirm=False, now=utc_now_naive())
