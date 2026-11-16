"""The review queue endpoints. Deciding needs ``approve_event_accounts``; reading needs it or ``manage_event_accounts``; sending a whole event's imports back to review is admin-level."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from gtm.modules.events import accounts_review as review
from gtm.modules.events import accounts_review_bulk as bulk
from gtm.modules.events import accounts_review_detail as detail
from gtm.modules.events import accounts_review_state as state
from gtm.modules.events.accounts_review_schemas import EventBulkDone, EventBulkIn, EventReopenAllDone, EventReviewDetail, EventReviewDone, EventReviewIn, EventReviewQueue, ReviewState
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(tags=["event accounts review"])


def _may_read(actor: Actor) -> None:
    if not (state.may_approve(actor) or actor.can("manage_event_accounts")):
        raise Forbidden("Reading an event's review queue isn't part of your role.")


@router.get("/{event_id}/accounts/review", response_model=EventReviewQueue)
async def get_event_account_review(event_id: uuid.UUID, session: DbSession, actor: CurrentActor, state_: Annotated[ReviewState, Query(alias="state")] = "pending") -> EventReviewQueue:
    """The companies in one review state (waiting, ignored or approved), grouped like the list."""
    _may_read(actor)
    return await review.queue(session, event_id, state_, actor)


@router.post("/{event_id}/accounts/review/reopen-all", response_model=EventReopenAllDone)
async def reopen_all_event_accounts(event_id: uuid.UUID, body: EventReviewIn, session: DbSession, actor: CurrentActor) -> EventReopenAllDone:
    """Send this event's imported rows back to review without importing again. Admin-level only; owners and matches stay and every row gets a history line."""
    if not actor.can("manage_sourcing"):
        raise Forbidden("Sending an event's imported accounts back to review is for admins.")
    return await review.reopen_all(session, event_id, actor.user_id, body.comment)


@router.post("/{event_id}/accounts/review/approve-group", response_model=EventBulkDone)
async def approve_event_account_group(event_id: uuid.UUID, body: EventBulkIn, session: DbSession, actor: CurrentActor) -> EventBulkDone:
    """Approve the waiting rows of one group that carry no blocking flag. 409 with the fresh count when it changed since the person looked; flagged rows are never included."""
    state.require_approver(actor)
    return await bulk.approve_group(session, event_id, body.group, body.expected_count, actor.user_id, body.comment)


@router.get("/{event_id}/accounts/{row_id}/review/detail", response_model=EventReviewDetail)
async def get_event_account_review_detail(event_id: uuid.UUID, row_id: uuid.UUID, session: DbSession, actor: CurrentActor, sequence_id: uuid.UUID | None = Query(None, description="Also check who this reviewed sequence would start at the company (read-only).")) -> EventReviewDetail:
    """The real reasons for one company: its group and the rule, the flags the enrol checks use, who would start, and its history."""
    _may_read(actor)
    return await detail.detail(session, actor, event_id, row_id, sequence_id)


@router.post("/{event_id}/accounts/{row_id}/approve", response_model=EventReviewDone)
async def approve_event_account(event_id: uuid.UUID, row_id: uuid.UUID, session: DbSession, actor: CurrentActor, body: EventReviewIn | None = None) -> EventReviewDone:
    state.require_approver(actor)
    return await review.approve(session, event_id, row_id, actor.user_id, body.comment if body else None)


@router.post("/{event_id}/accounts/{row_id}/ignore", response_model=EventReviewDone)
async def ignore_event_account(event_id: uuid.UUID, row_id: uuid.UUID, body: EventReviewIn, session: DbSession, actor: CurrentActor) -> EventReviewDone:
    state.require_approver(actor)
    return await review.ignore(session, event_id, row_id, actor.user_id, body.comment)


@router.post("/{event_id}/accounts/{row_id}/reopen", response_model=EventReviewDone)
async def reopen_event_account(event_id: uuid.UUID, row_id: uuid.UUID, body: EventReviewIn, session: DbSession, actor: CurrentActor) -> EventReviewDone:
    state.require_approver(actor)
    return await review.reopen(session, event_id, row_id, actor.user_id, body.comment)
