"""Reviewing researched accounts: approve, ignore and comment, one at a time or in bulk. Voice uploads go through /api/v1, as all uploads do."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Response
from sqlalchemy import select

from gtm.modules.partner_accounts import routing as partner_routing
from gtm.modules.sourcing import ignored, import_owners, review
from gtm.modules.sourcing.ignored_schemas import IgnoredPage, UnignoreAccounts
from gtm.modules.sourcing.models import CommentAudioRecord, ReviewCommentRecord, SourcingAccountRecord
from gtm.modules.sourcing.schemas import AccountIds, CommentOnAccounts, IgnoreAccounts, ReviewResult, SkippedAccount
from gtm.modules.sourcing.vocabulary import REVIEW_CAPABILITY, Motion, Section, may_review
from gtm.platform import workspace
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.pagination import Paging
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/sourcing", tags=["sourcing"])


def allowed_sections(actor: Actor) -> set[str]:
    return {section for section in REVIEW_CAPABILITY if may_review(actor.can, section)}


def result_of(outcome: review.Outcome) -> ReviewResult:
    return ReviewResult(changed=outcome.changed, skipped=[SkippedAccount(**skipped) for skipped in outcome.skipped])


@router.post("/queue/approve", response_model=ReviewResult)
async def approve_sourced_accounts(body: AccountIds, session: DbSession, actor: CurrentActor) -> ReviewResult:
    """Move these to Account Backlog."""
    now = utc_now_naive()
    outcome = await review.approve(session, actor.user_id, allowed_sections(actor), body.ids, now)
    await import_owners.apply(session, actor, allowed_sections(actor), body.ids, now)  # an imported row goes to the AE its file named
    return result_of(outcome)


@router.post("/queue/route-to-partnerships", response_model=ReviewResult)
async def route_sourced_accounts_to_partnerships(body: AccountIds, session: DbSession, actor: CurrentActor) -> ReviewResult:
    """These are partners, not customers: to Partner sourcing's review queue with their research, each sales row closing as routed."""
    if "sales" not in allowed_sections(actor) or not actor.can(workspace.CAPABILITY):
        raise Forbidden("Routing to Partnerships takes reviewing Account Research and working in Partnerships.")
    return result_of(await partner_routing.from_research(session, actor.user_id, body.ids, utc_now_naive()))


@router.post("/queue/ignore", response_model=ReviewResult)
async def ignore_sourced_accounts(body: IgnoreAccounts, session: DbSession, actor: CurrentActor) -> ReviewResult:
    """Keep these out of research until their review date, or for good if they have none."""
    return result_of(await review.ignore(session, actor.user_id, allowed_sections(actor), body.ids, body.reason, body.review_after, body.comment, utc_now_naive()))


@router.get("/ignored", response_model=IgnoredPage)
async def list_ignored_sourced_accounts(
    section: Section, session: DbSession, actor: CurrentActor, paging: Paging, motion: Motion | None = None, reason: ignored.IgnoredReason | None = None,
    comes_back: ignored.ComesBack | None = None, by: uuid.UUID | None = None, q: str | None = None, sort: ignored.IgnoredSort = "comes_back",
) -> IgnoredPage:  # fmt: skip
    """Account Research's Ignored view: every ignored or set-aside account in the section, across the motions."""
    if section not in allowed_sections(actor):
        raise Forbidden("This sourcing section isn't part of your role.")
    return await ignored.listed(session, section, utc_now_naive().date(), motion=motion, reason=reason, comes_back=comes_back, by=by, q=q, sort=sort, limit=paging.limit, offset=paging.offset)


@router.post("/ignored/unignore", response_model=ReviewResult)
async def unignore_sourced_accounts(body: UnignoreAccounts, session: DbSession, actor: CurrentActor) -> ReviewResult:
    """Back to their motion's Account Research queue for a fresh review, noted on each account's thread."""
    return result_of(await ignored.unignore(session, actor.user_id, allowed_sections(actor), body.ids, body.note, utc_now_naive()))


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
