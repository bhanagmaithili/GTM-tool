"""Pausing a campaign by hand. Reps do this from the contact, the Review & send card or the account (spec 30.1)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.outreach import account_campaigns, pauses
from gtm.modules.outreach.account_campaigns import AccountsCampaignsResult, PauseAccountsBody, SkipAccountsBody, StopPreview
from gtm.modules.outreach.schemas import KeepPausedBody, PauseAllResult, PauseBody, PauseView, ResumeBody
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/outreach", tags=["outreach"])


@router.post("/enrollments/{enrollment_id}/pause", response_model=PauseView)
async def pause_campaign(enrollment_id: uuid.UUID, body: PauseBody, session: DbSession, actor: CurrentActor) -> PauseView:
    return await pauses.pause_one(session, actor, enrollment_id, body, utc_now_naive())


@router.post("/accounts/{company_id}/pause-all", response_model=PauseAllResult)
async def pause_all_campaigns(company_id: uuid.UUID, body: PauseBody, session: DbSession, actor: CurrentActor) -> PauseAllResult:
    return await pauses.pause_account(session, actor, company_id, body, utc_now_naive())


@router.post("/accounts/pause-all", response_model=AccountsCampaignsResult)
async def pause_campaigns_at_accounts(body: PauseAccountsBody, session: DbSession, actor: CurrentActor) -> AccountsCampaignsResult:
    """The Accounts list's bulk Pause: every running campaign at the picked accounts, with one reason."""
    return await account_campaigns.pause_accounts(session, actor, body, utc_now_naive())


@router.post("/accounts/skip-step", response_model=AccountsCampaignsResult)
async def skip_campaign_steps_at_accounts(body: SkipAccountsBody, session: DbSession, actor: CurrentActor) -> AccountsCampaignsResult:
    """The Accounts list's bulk Skip: each running campaign's current step, the one-step skip."""
    return await account_campaigns.skip_accounts(session, actor, body)


@router.get("/accounts/{company_id}/stop-all", response_model=StopPreview)
async def preview_stop_for_account(company_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> StopPreview:
    """Every open campaign at the account, and whether it's the rep's to stop: what the confirmation lists."""
    return await account_campaigns.stop_preview(session, actor, company_id)


@router.post("/accounts/{company_id}/stop-all", response_model=AccountsCampaignsResult)
async def stop_for_account(company_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> AccountsCampaignsResult:
    """The rep's own "Stop for this account": ends every open campaign there they may change. Nothing else ends campaigns for a whole account."""
    return await account_campaigns.stop_account(session, actor, company_id, utc_now_naive())


@router.post("/pauses/{pause_id}/resume", response_model=PauseView)
async def resume_campaign(pause_id: uuid.UUID, body: ResumeBody, session: DbSession, actor: CurrentActor) -> PauseView:
    return await pauses.resume(session, actor, pause_id, body, utc_now_naive())


@router.post("/pauses/{pause_id}/keep-paused", response_model=PauseView)
async def keep_campaign_paused(pause_id: uuid.UUID, body: KeepPausedBody, session: DbSession, actor: CurrentActor) -> PauseView:
    return await pauses.keep_paused(session, actor, pause_id, body.resume_on, utc_now_naive())


@router.get("/pauses", response_model=list[PauseView])
async def list_campaign_pauses(session: DbSession, _actor: CurrentActor, contact_id: uuid.UUID | None = None, company_id: uuid.UUID | None = None) -> list[PauseView]:
    if not contact_id and not company_id:
        raise Unprocessable("Say which contact or account.")
    return await pauses.list_for(session, contact_id=contact_id, company_id=company_id)
