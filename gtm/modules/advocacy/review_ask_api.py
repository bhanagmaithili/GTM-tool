"""Review asks (Marketing): who may be asked, the draft, the owner's send (OFF until Rakesh approves), and the outcome audit."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from gtm.integrations.gmail import Gmail, gmail_client
from gtm.modules.advocacy import permissions, review_ask as service, review_ask_outcomes as outcomes
from gtm.modules.advocacy.review_ask_schemas import (
    AskAudit, ReviewAskCandidate, ReviewAskDraft, ReviewAskDraftIn, ReviewAskSendIn, ReviewAskSent, ReviewAskSettings, ReviewAskSettingsChange,
)  # fmt: skip
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/advocacy/review-asks", tags=["advocacy"])


def _gmail() -> Gmail:
    return gmail_client()


GoogleMail = Annotated[Gmail, Depends(_gmail)]


@router.get("/settings", response_model=ReviewAskSettings)
async def get_review_ask_settings(session: DbSession, actor: CurrentActor) -> ReviewAskSettings:
    """The monthly check and the sending switch (both OFF until turned on), and the review link for each site."""
    permissions.require_marketing(actor)
    return await service.settings_view(session)


@router.put("/settings", response_model=ReviewAskSettings)
async def put_review_ask_settings(body: ReviewAskSettingsChange, session: DbSession, actor: CurrentActor) -> ReviewAskSettings:
    """Admins only. Turn the monthly check on, turn sending on (after Rakesh approves), and set the review links."""
    permissions.require_marketing(actor)
    if not actor.is_admin:
        raise Forbidden("Only an admin changes these settings.")
    return await service.save_settings(session, body)


@router.get("/candidates", response_model=list[ReviewAskCandidate])
async def list_review_ask_candidates(session: DbSession, actor: CurrentActor) -> list[ReviewAskCandidate]:
    """Customers who may be asked for a review today: a permission on record, outside the cool-down, with an account owner."""
    permissions.require_marketing(actor)
    return await service.eligible(session)


@router.post("/draft", response_model=ReviewAskDraft, status_code=201)
async def draft_review_ask(body: ReviewAskDraftIn, session: DbSession, actor: CurrentActor) -> ReviewAskDraft:
    """Draft one Review ask in Review and send for the account owner. Nothing is sent."""
    permissions.require_marketing(actor)
    made = await service.draft(session, body.account_id, body.site, utc_now_naive(), by=actor.user_id)
    await session.commit()
    return made


@router.post("/{piece_id}/send", response_model=ReviewAskSent)
async def send_review_ask(piece_id: uuid.UUID, body: ReviewAskSendIn, session: DbSession, actor: CurrentActor, gmail: GoogleMail) -> ReviewAskSent:
    """The account owner sends an approved ask from their own Gmail. Refused while sending is off."""
    permissions.require_marketing(actor)
    return await service.send(session, actor, gmail, piece_id, body, utc_now_naive())


@router.get("/audit", response_model=AskAudit)
async def get_review_ask_audit(session: DbSession, actor: CurrentActor) -> AskAudit:
    """Asks nobody closed, agreed asks never finished, asks inside another's cool-down, approved asks never sent."""
    permissions.require_marketing(actor)
    return await service.audit(session)


@router.get("/outcomes", response_model=outcomes.OutcomeReport)
async def get_review_ask_outcomes(session: DbSession, actor: CurrentActor, months: int = 6, kind: str = "review") -> outcomes.OutcomeReport:
    """Asks sent, answered, agreed and published, per month and per client (the last `months` months; `kind=all` counts every kind of ask). Read-only."""
    permissions.require_marketing(actor)
    return await outcomes.outcomes(session, months, kind)


@router.get("/outcomes/export", response_class=Response, responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}})
async def export_review_ask_outcomes(session: DbSession, actor: CurrentActor, months: int = 6, kind: str = "review") -> Response:
    """The same report as a CSV, one row per client per month."""
    permissions.require_marketing(actor)
    content = outcomes.to_csv(await outcomes.outcomes(session, months, kind))
    return Response(content="\ufeff" + content, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="review-ask-outcomes-{utc_now_naive():%Y-%m-%d}.csv"'})
