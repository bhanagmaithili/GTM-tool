"""E49: GET/PUT /events/{id}/followup (the reviewed sequence for each rating), POST /events/{id}/followup/start, and the post-event review's read and decision."""

from __future__ import annotations

import uuid

from fastapi import APIRouter
from sqlalchemy import select

from gtm.modules.events import accounts_service as service
from gtm.modules.events import followup, post_review
from gtm.modules.events.followup_schemas import (
    EventFollowup,
    FollowupChange,
    FollowupRating,
    FollowupStarted,
    PostReview,
    PostReviewDecide,
    PostReviewDraft,
)
from gtm.modules.sequences.models import SequenceRecord
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

router = APIRouter()


def _marketing(actor: Actor) -> None:
    if not actor.can("marketing_workspace"):
        raise Forbidden("Follow-up from the event is for the Marketing team.")


async def _view(session, actor: Actor, event_id: uuid.UUID) -> EventFollowup:
    rows = await followup.mapping(session, event_id)
    names = (
        dict(
            (
                await session.execute(
                    select(SequenceRecord.id, SequenceRecord.name).where(
                        SequenceRecord.id.in_([r.sequence_id for r in rows])
                    )
                )
            )
            .tuples()
            .all()
        )
        if rows
        else {}
    )
    return EventFollowup(
        can_edit=actor.can("marketing_workspace"),
        ratings=[
            FollowupRating(
                rating=r.rating,
                sequence_id=r.sequence_id,
                sequence_name=names.get(r.sequence_id),
                started_at=r.started_at,
                people_enrolled=r.people_enrolled,
                people_left_out=r.people_left_out,
            )
            for r in rows
        ],
    )  # type: ignore[arg-type]


@router.get("/{event_id}/followup", response_model=EventFollowup)
async def event_followup(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EventFollowup:
    await service.event_of(session, event_id)
    return await _view(session, actor, event_id)


@router.put("/{event_id}/followup", response_model=EventFollowup)
async def event_followup_save(
    event_id: uuid.UUID, body: FollowupChange, session: DbSession, actor: CurrentActor
) -> EventFollowup:
    """Name the reviewed sequence for each rating (a rating left out is cleared). A sequence that is not reviewed is refused."""
    _marketing(actor)
    await followup.save_mapping(session, actor, event_id, {"hot": body.hot, "warm": body.warm, "cold": body.cold})
    await session.commit()
    return await _view(session, actor, event_id)


@router.post("/{event_id}/followup/start", response_model=FollowupStarted)
async def event_followup_start(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> FollowupStarted:
    """Enrol the event's open leads by rating. Nothing is sent: every email step waits for a person's approval in Review and send."""
    result = await followup.start(session, actor, event_id)
    await session.commit()
    return FollowupStarted(**result)


async def _post_view(session, actor: Actor, event_id: uuid.UUID) -> PostReview:
    row = await post_review.row_of(session, event_id)
    if row is None:
        return PostReview(event_id=event_id, status="none")
    ids = {uuid.UUID(str(u)) for u in row.reviewers or []} | ({row.decided_by_id} if row.decided_by_id else set())
    names = (
        dict(
            (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).tuples().all()
        )
        if ids
        else {}
    )
    ref = lambda u: PersonRef(id=u, name=names.get(u, "Someone"))  # noqa: E731
    draft = PostReviewDraft(**row.review) if row.review else None
    return PostReview(
        event_id=event_id, status=row.status, due_on=row.due_on.isoformat(), asked_at=row.asked_at, reviewers=[ref(uuid.UUID(str(u))) for u in row.reviewers or []], draft=draft, decision=row.decision,  # type: ignore[arg-type]
        decision_note=row.decision_note, decided_by=ref(row.decided_by_id) if row.decided_by_id else None, decided_at=row.decided_at, can_decide=actor.can("manage_events") or actor.can("manage_sourcing"),
    )  # fmt: skip


@router.get("/{event_id}/post-review", response_model=PostReview)
async def event_post_review(event_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> PostReview:
    await service.event_of(session, event_id)
    return await _post_view(session, actor, event_id)


@router.put("/{event_id}/post-review/decision", response_model=PostReview)
async def event_post_review_decide(
    event_id: uuid.UUID, body: PostReviewDecide, session: DbSession, actor: CurrentActor
) -> PostReview:
    """Save the repeat, drop or change decision on the event (who and when). Anyone who manages events may; nothing else changes because of it."""
    if not (actor.can("manage_events") or actor.can("manage_sourcing")):
        raise Forbidden("Deciding about an event isn't part of your role.")
    await post_review.decide(
        session, await service.event_of(session, event_id), actor.user_id, body.decision, body.note, utc_now_naive()
    )
    await session.commit()
    return await _post_view(session, actor, event_id)
