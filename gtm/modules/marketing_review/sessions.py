"""The Review notes box and the action items: one saved session per period; an item with an owner is a Marketing task on that person's list and one bell, once."""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import tell
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.marketing_review.models import ReviewItemRecord, ReviewSessionRecord
from gtm.modules.marketing_review.schemas import MarketingReviewItem, MarketingPastReview
from gtm.modules.tasks.repo import tasks
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

SOURCE = "marketing_review"
LONGEST_ITEM, LONGEST_NOTES = 400, 20000


async def find(session: AsyncSession, period: str, start: date) -> ReviewSessionRecord | None:
    return await session.scalar(select(ReviewSessionRecord).where(ReviewSessionRecord.period == period, ReviewSessionRecord.period_start == start))


async def _get_or_make(session: AsyncSession, actor: Actor, period: str, start: date) -> ReviewSessionRecord:
    made = await find(session, period, start)
    if made is None:
        now = utc_now_naive()
        # Two first saves for a period at once: the second finds the first's row instead of failing on the unique (period, period_start).
        await session.execute(pg_insert(ReviewSessionRecord).values(id=uuid.uuid4(), period=period, period_start=start, notes="", created_by_id=actor.user_id, updated_by_id=actor.user_id, created_at=now, updated_at=now)
                              .on_conflict_do_nothing(index_elements=["period", "period_start"]))
        made = await find(session, period, start)
    return made


def _view(item: ReviewItemRecord) -> MarketingReviewItem:
    return MarketingReviewItem(id=item.id, channel=item.channel, owner_user_id=item.owner_user_id, owner_name=item.owner_name, text=item.text, due_on=item.due_on, has_task=item.task_id is not None)


async def items_of(session: AsyncSession, made: ReviewSessionRecord) -> list[MarketingReviewItem]:
    rows = (await session.scalars(select(ReviewItemRecord).where(ReviewItemRecord.session_id == made.id).order_by(ReviewItemRecord.created_at))).all()
    return [_view(r) for r in rows]


async def save_notes(session: AsyncSession, actor: Actor, period: str, start: date, notes: str) -> bool:
    if len(notes) > LONGEST_NOTES:
        raise Unprocessable("Those notes are too long to keep; trim them.")
    made = await _get_or_make(session, actor, period, start)
    made.notes, made.updated_by_id, made.updated_at = notes, actor.user_id, utc_now_naive()
    return True


async def _task(session: AsyncSession, actor: Actor, item: ReviewItemRecord, made: ReviewSessionRecord, now: datetime) -> None:
    """The Marketing task for the owner (under the channel's program) and their bell, once."""
    program = None
    if item.channel:
        row = (await session.execute(select(MotionRecord).join(ChannelRecord, ChannelRecord.motion_id == MotionRecord.id).where(func.lower(ChannelRecord.name) == item.channel.lower()).limit(1))).scalar_one_or_none()
        program = (row.program_value or row.key) if row else None
    item.task_id = uuid.uuid4()
    due = datetime.combine(item.due_on, time(12, 0)) if item.due_on else now + timedelta(days=7)
    await session.execute(tasks.insert().values(
        id=item.task_id, entity_type="marketing", entity_id=item.task_id, task_type="manual", title=item.text[:500], description=f"From the {made.period} channel review of {made.period_start:%d %b %Y}.", status="open", priority="medium",
        source=SOURCE, system_key=f"{SOURCE}:{item.id}", due_at=due, assigned_to_id=item.owner_user_id, created_by_id=actor.user_id, program=program, channel=item.channel,
        action_payload={"item_type": SOURCE, "review_item_id": str(item.id)}, created_at=now, updated_at=now, workspace="marketing",
    ))  # fmt: skip
    await tell.bell(session, item.owner_user_id, "review_action", "An action from the channel review", item.text[:300], None, now, dedupe=f"{SOURCE}:{item.id}", side="marketing")


async def add_item(session: AsyncSession, actor: Actor, period: str, start: date, *, text: str, channel: str | None, owner_user_id: uuid.UUID | None, due_on: date | None) -> MarketingReviewItem:
    """An action item for a channel owner. With an owner it becomes their task and bell at once; with none it waits as "no owner yet" and nothing is sent."""
    if not text.strip():
        raise Unprocessable("Write the action item.")
    made = await _get_or_make(session, actor, period, start)
    now = utc_now_naive()
    name = await session.scalar(select(UserRecord.name).where(UserRecord.id == owner_user_id, UserRecord.is_active.is_(True))) if owner_user_id else None
    if owner_user_id and name is None:
        raise NotFound("That person isn't there, or isn't active.")
    item = ReviewItemRecord(id=uuid.uuid4(), session_id=made.id, channel=channel, owner_user_id=owner_user_id, owner_name=name, text=text.strip()[:LONGEST_ITEM], due_on=due_on, created_by_id=actor.user_id, created_at=now)
    session.add(item)
    await session.flush()
    if owner_user_id:
        await _task(session, actor, item, made, now)
    return _view(item)


async def past(session: AsyncSession, limit: int = 30) -> list[MarketingPastReview]:
    rows = (await session.scalars(select(ReviewSessionRecord).order_by(ReviewSessionRecord.period_start.desc()).limit(limit))).all()
    counts = dict((await session.execute(select(ReviewItemRecord.session_id, func.count()).group_by(ReviewItemRecord.session_id))).all())
    return [MarketingPastReview(session_id=r.id, period=r.period, period_start=r.period_start, items=int(counts.get(r.id, 0)), has_notes=bool(r.notes.strip())) for r in rows]
