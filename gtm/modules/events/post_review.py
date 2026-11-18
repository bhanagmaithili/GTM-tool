"""E49-1: the post-event review. When an event is Done the CRM schedules a review for five days later. On that day the daily sweep asks Studio's events.review agent for it
(the same job and Results payload as "last edition's lessons", but about this event itself), the people named as reviewers get a task to read the draft, and the
decision (repeat, drop or change) is saved on the event with who and when. Nothing is sent; nothing changes because of the draft or the decision.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import audit_call, checklist, config, results_review
from gtm.modules.events.followup_models import EventPostReviewRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.outreach.system_tasks import tasks as task_table
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform import workspace
from gtm.platform.errors import Conflict, NotFound, Unprocessable

DELAY_DAYS = 5
DECISIONS = ("repeat", "drop", "change")
KEY = "event_post_review"

logger = logging.getLogger(__name__)


def _texts(value: Any) -> list[str]:
    return [str(x)[:600] for x in value if isinstance(x, str | int | float)] if isinstance(value, list) else []


async def row_of(session: AsyncSession, event_id: uuid.UUID) -> EventPostReviewRecord | None:
    return await session.scalar(
        select(EventPostReviewRecord).where(
            EventPostReviewRecord.event_id == event_id, EventPostReviewRecord.workspace == workspace.current(session)
        )
    )


async def schedule(session: AsyncSession, event: EventRecord, now: datetime) -> EventPostReviewRecord:
    """Called when the event becomes Done: one review, five days on. Idempotent (an event reopened and finished again keeps its first)."""
    found = await row_of(session, event.id)
    if found is not None:
        return found
    row = EventPostReviewRecord(
        id=uuid.uuid4(),
        event_id=event.id,
        workspace=workspace.current(session),
        due_on=(now + timedelta(days=DELAY_DAYS)).date(),
        status="scheduled",
        reviewers=[],
        created_at=now,
    )
    session.add(row)
    await session.flush()
    return row


async def _reviewer_tasks(session: AsyncSession, event: EventRecord, row: EventPostReviewRecord, now: datetime) -> None:
    """One task per named reviewer to read the draft (only while the Event tasks switch is on)."""
    settings = await config.get(session)
    reviewers = [uuid.UUID(str(u)) for u in settings.get("post_review_reviewers", [])]
    row.reviewers = [str(u) for u in reviewers]
    if not settings["tasks_enabled"]:
        return
    for user_id in reviewers:
        key = f"{KEY}:{event.id}:{user_id}"
        if await session.scalar(select(task_table.c.id).where(task_table.c.system_key == key).limit(1)):
            continue
        due = await checklist.due_at_for(session, user_id, (now + timedelta(days=3)).date())
        await session.execute(task_table.insert().values(
            id=uuid.uuid4(), entity_type="event", entity_id=event.id, task_type="manual", title=f"{event.name}: read the post-event review and say repeat, drop or change", description=None, status="open", priority="medium",
            source=checklist.TASK_SOURCE, recommended_action=None, action_payload={"event_id": str(event.id), "post_review": True}, system_key=key, due_at=due, assigned_to_id=user_id,
            created_at=now, updated_at=now, workspace=await checklist.task_workspace(session, user_id, event.workspace),
        ))  # fmt: skip


async def _start_audit(session: AsyncSession, event: EventRecord | None = None) -> None:
    """Done + 5 days: start the marketing plan's event_review audit, once per event at the moment its review is asked. Tolerant of the hook not being merged yet; it never raises, never sends and never blocks the review."""
    try:
        from gtm.modules.marketing_plan import audit_hooks
    except ImportError:
        return
    try:
        await audit_hooks.after_event(session, audit_call.context_for(event))
    except Exception:  # noqa: BLE001 - an audit that can't start never stops an event review
        logger.warning("event_review audit not started", exc_info=True)


async def ask_due(session: AsyncSession, now: datetime) -> dict[str, int]:
    """The daily sweep: ask for every scheduled review whose day has come. A slot that is off leaves it scheduled to be tried again tomorrow. The caller commits."""
    asked = waiting = 0
    today = now.replace(tzinfo=UTC).astimezone(await checklist.zone_for(session, None)).date()
    for row in (
        await session.scalars(
            select(EventPostReviewRecord).where(
                EventPostReviewRecord.status == "scheduled", EventPostReviewRecord.due_on <= today
            )
        )
    ).all():
        event = await session.get(EventRecord, row.event_id)
        if event is None:
            continue
        try:
            run = await results_review.queue_own(session, event, now)
        except Conflict:  # the events.review slot is off or has no agent yet, or one is already running
            waiting += 1
            continue
        row.status, row.asked_at, row.run_id = "asked", now, run.id
        await _reviewer_tasks(session, event, row, now)
        await _start_audit(session, event)
        asked += 1
    return {"asked": asked, "waiting": waiting}


async def keep_draft(
    session: AsyncSession, event_id: uuid.UUID, run: StudioRunRecord, output: dict[str, Any], now: datetime
) -> None:
    row = await session.scalar(
        select(EventPostReviewRecord)
        .where(EventPostReviewRecord.event_id == event_id)
        .order_by(EventPostReviewRecord.created_at.desc())
        .limit(1)
    )
    if row is None:
        return
    say = output.get("recommendation")
    row.review = {
        "summary": str(output.get("summary") or "")[:4000],
        "vs_goal": output.get("vs_goal") if isinstance(output.get("vs_goal"), dict) else {},
        "what_worked": _texts(output.get("what_worked")),
        "what_didnt": _texts(output.get("what_didnt")),
        "recommendation": say if say in DECISIONS else None,
        "reasons": _texts(output.get("reasons")),
        "next_year_notes": str(output.get("next_year_notes") or "")[:4000],
    }
    row.run_id = run.id


async def decide(
    session: AsyncSession, event: EventRecord, who: uuid.UUID, decision: str, note: str | None, now: datetime
) -> EventPostReviewRecord:
    """Save the repeat, drop or change word on the event, with who and when. It may be changed later; each save replaces the last. The caller commits."""
    if decision not in DECISIONS:
        raise Unprocessable("Say repeat, drop or change.")
    row = await row_of(session, event.id)
    if row is None:
        raise NotFound("This event has no post-event review: it is scheduled when the event is Done.")
    row.decision, row.decision_note, row.decided_by_id, row.decided_at = (
        decision,
        (note or "").strip()[:2000] or None,
        who,
        now,
    )
    await session.flush()
    return row


def due_text(due_on: date) -> str:
    return due_on.isoformat()
