"""Pausing a campaign by hand. Reps do this from the contact, the Review & send card or the account (spec 30.1)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.outreach import pause_review, pauses
from gtm.modules.outreach.pause_review_schemas import Approved, PauseReviewBody, PauseReviewResult, PauseToReview, ReviewDecision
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


@router.post("/pause-reviews", response_model=PauseReviewResult, status_code=201)
async def pause_for_review(body: PauseReviewBody, session: DbSession, actor: CurrentActor) -> PauseReviewResult:
    """A rep's Pause: this prospect, or every running campaign at one or several accounts. It's paused now, and waits for Annie's review."""
    return await pause_review.pause(session, actor, body, utc_now_naive())


@router.get("/pause-reviews", response_model=list[PauseToReview])
async def list_pauses_to_review(session: DbSession, actor: CurrentActor) -> list[PauseToReview]:
    """Pauses to review, for admins and the Head of Sales."""
    return await pause_review.to_review(session, actor)


@router.post("/pause-reviews/{batch_id}/approve", response_model=Approved)
async def approve_pause(batch_id: uuid.UUID, body: ReviewDecision, session: DbSession, actor: CurrentActor) -> Approved:
    """Approve keeps it paused. With mark_not_a_fit, a whole-account pause or hold also marks the account Not a fit."""
    return await pause_review.approve(session, actor, batch_id, body.note, utc_now_naive(), mark_not_a_fit=body.mark_not_a_fit)


@router.post("/pause-reviews/{batch_id}/send-back", status_code=204)
async def send_pause_back(batch_id: uuid.UUID, body: ReviewDecision, session: DbSession, actor: CurrentActor) -> None:
    """The campaign carries on, and the rep gets a bell."""
    await pause_review.send_back(session, actor, batch_id, body.note, utc_now_naive())
