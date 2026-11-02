"""Reviewing researched accounts: approve, ignore and comment, one at a time or in bulk. Voice uploads go through /api/v1, as all uploads do."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Response
from sqlalchemy import select

from gtm.modules.sourcing import review
from gtm.modules.sourcing.models import CommentAudioRecord, ReviewCommentRecord, SourcingAccountRecord
from gtm.modules.sourcing.schemas import AccountIds, CommentOnAccounts, IgnoreAccounts, ReviewResult, SkippedAccount
from gtm.modules.sourcing.vocabulary import REVIEW_CAPABILITY
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/sourcing", tags=["sourcing"])


def allowed_sections(actor: Actor) -> set[str]:
    return {section for section, capability in REVIEW_CAPABILITY.items() if actor.can(capability)}


def result_of(outcome: review.Outcome) -> ReviewResult:
    return ReviewResult(changed=outcome.changed, skipped=[SkippedAccount(**skipped) for skipped in outcome.skipped])


@router.post("/queue/approve", response_model=ReviewResult)
async def approve_sourced_accounts(body: AccountIds, session: DbSession, actor: CurrentActor) -> ReviewResult:
    """Move these to Account Backlog."""
    return result_of(await review.approve(session, actor.user_id, allowed_sections(actor), body.ids, utc_now_naive()))


@router.post("/queue/ignore", response_model=ReviewResult)
async def ignore_sourced_accounts(body: IgnoreAccounts, session: DbSession, actor: CurrentActor) -> ReviewResult:
    """Keep these out of research until their review date, or for good if they have none."""
    return result_of(await review.ignore(session, actor.user_id, allowed_sections(actor), body.ids, body.reason, body.review_after, body.comment, utc_now_naive()))


@router.post("/queue/{row_id}/merge-duplicate", response_model=ReviewResult)
async def merge_sourced_duplicate(row_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ReviewResult:
    """It's the account already in the CRM: close this row on that account."""
    return result_of(await review.settle_duplicate(session, actor.user_id, allowed_sections(actor), row_id, True, utc_now_naive()))


@router.post("/queue/{row_id}/not-duplicate", response_model=ReviewResult)
async def clear_sourced_duplicate(row_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ReviewResult:
    """It's a different company: take the flag off."""
    return result_of(await review.settle_duplicate(session, actor.user_id, allowed_sections(actor), row_id, False, utc_now_naive()))


@router.post("/queue/comment", response_model=ReviewResult)
async def comment_on_sourced_accounts(body: CommentOnAccounts, session: DbSession, actor: CurrentActor) -> ReviewResult:
    """Ask Studio to look at these again, with what should change."""
    return result_of(await review.comment(session, actor.user_id, allowed_sections(actor), body.ids, body.text, utc_now_naive()))


@router.get("/comments/{comment_id}/audio", response_class=Response, responses={200: {"content": {"audio/*": {"schema": {"type": "string", "format": "binary"}}}}})
async def get_review_comment_audio(comment_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    comment = await session.get(ReviewCommentRecord, comment_id)
    account = await session.get(SourcingAccountRecord, comment.sourcing_account_id) if comment else None
    if comment is None or account is None or comment.audio_id is None:
        raise NotFound("That recording doesn't exist.")
    if account.section not in allowed_sections(actor):
        raise Forbidden("This sourcing section isn't part of your role.")
    found = (await session.execute(select(CommentAudioRecord.content_type, CommentAudioRecord.data).where(CommentAudioRecord.id == comment.audio_id))).first()
    if found is None:
        raise NotFound("That recording doesn't exist.")
    return Response(content=found.data, media_type=found.content_type)
