"""Goals: add one, change its target (append only), read them with their history. Reads write nothing; every write commits once in the caller."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_goals import history, vocabulary
from gtm.modules.marketing_goals.models import GoalRecord, GoalTargetRecord
from gtm.modules.marketing_goals.schemas import AppliesChoice, GoalBody, GoalChange, GoalTarget, GoalView, TargetChange
from gtm.modules.marketing_plan.channel_types import entry_of
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

def category_of(channel: ChannelRecord) -> str | None:
    """The channel's category, worked out by the channel registry (track A: marketing_plan.channel_types), never stored."""
    entry = entry_of(channel.name)
    return entry.category if entry else None


def _person(user: UserRecord | None) -> PersonRef | None:
    return PersonRef(id=user.id, name=user.name) if user else None


async def _users(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, UserRecord]:
    return {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}


def _check_thresholds(red: float, orange: float) -> None:
    if not 0 <= red < orange <= 1000:
        raise Unprocessable("The red threshold must be lower than the orange one (for example 50 and 75).")


async def _applies_to(session: AsyncSession, level: str, value: str) -> tuple[dict[str, object], str]:
    value = value.strip()
    if level == "motion":
        found = (await session.scalars(select(MotionRecord))).all()
        motion = next((m for m in found if value.lower() in (m.key.lower(), m.name.lower())), None)
        if motion is None:
            raise Unprocessable("That motion isn't in the plan.")
        return {"motion_id": motion.id}, motion.name
    if level == "category":
        category = next((c for c in vocabulary.CATEGORIES if c.lower() == value.lower()), None)
        if category is None:
            raise Unprocessable(f"Category is one of: {', '.join(vocabulary.CATEGORIES)}.")
        return {"category": category}, category
    if level == "channel":
        try:
            channel = await session.get(ChannelRecord, uuid.UUID(value))
        except ValueError:
            channel = None
        if channel is None:
            raise Unprocessable("That channel isn't in the plan.")
        return {"channel_id": channel.id}, channel.name
    raise Unprocessable("Level is motion, category or channel.")


async def add_goal(session: AsyncSession, actor_id: uuid.UUID, body: GoalBody, today: date | None = None) -> GoalRecord:
    today = today or utc_now_naive().date()
    if body.metric not in vocabulary.METRICS:
        raise Unprocessable("Metric is a result. Pieces per period is the channel's output goal and is set on the channel, not here.")
    if body.measured not in vocabulary.MEASURED:
        raise Unprocessable("Measured is each week, each month, each quarter or by a date.")
    if body.measured == "date" and body.by_date is None:
        raise Unprocessable("Choose the date this goal is measured by.")
    if await session.get(UserRecord, body.owner_user_id) is None:
        raise Unprocessable("Choose an owner.")
    red = vocabulary.RED_BELOW if body.red_below is None else body.red_below
    orange = vocabulary.ORANGE_BELOW if body.orange_below is None else body.orange_below
    _check_thresholds(red, orange)
    where, _ = await _applies_to(session, body.level, body.applies_to)
    effective = history.effective_date(body.effective_from, body.measured, today, body.effective_date)
    goal = GoalRecord(level=body.level, metric=body.metric, measured=body.measured, by_date=body.by_date if body.measured == "date" else None,
                      owner_user_id=body.owner_user_id, red_below=red, orange_below=orange, created_by_id=actor_id, **where)
    session.add(goal)
    await session.flush()
    session.add(GoalTargetRecord(goal_id=goal.id, target=body.target, effective_from=effective, reason=None, by_id=actor_id, at=utc_now_naive()))
    await session.flush()
    return goal


async def change_target(session: AsyncSession, actor_id: uuid.UUID, goal_id: uuid.UUID, body: TargetChange, today: date | None = None) -> GoalRecord:
    """Appends a target. Nothing earlier is touched, so earlier periods keep the target that applied then."""
    today = today or utc_now_naive().date()
    goal = await _goal(session, goal_id)
    effective = history.effective_date(body.effective_from, goal.measured, today, body.effective_date)
    session.add(GoalTargetRecord(goal_id=goal.id, target=body.target, effective_from=effective, reason=(body.reason or "").strip() or None, by_id=actor_id, at=utc_now_naive()))
    await session.flush()
    return goal


async def change_goal(session: AsyncSession, goal_id: uuid.UUID, body: GoalChange) -> GoalRecord:
    goal = await _goal(session, goal_id)
    if body.owner_user_id is not None:
        if await session.get(UserRecord, body.owner_user_id) is None:
            raise Unprocessable("Choose an owner.")
        goal.owner_user_id = body.owner_user_id
    red = float(goal.red_below) if body.red_below is None else body.red_below
    orange = float(goal.orange_below) if body.orange_below is None else body.orange_below
    _check_thresholds(red, orange)
    goal.red_below, goal.orange_below = red, orange
    await session.flush()
    return goal


async def archive(session: AsyncSession, goal_id: uuid.UUID) -> GoalRecord:
    goal = await _goal(session, goal_id)
    goal.archived_at = goal.archived_at or utc_now_naive()
    await session.flush()
    return goal


async def _goal(session: AsyncSession, goal_id: uuid.UUID) -> GoalRecord:
    goal = await session.get(GoalRecord, goal_id)
    if goal is None:
        raise NotFound("That goal isn't there.")
    return goal


async def views(session: AsyncSession, goals: list[GoalRecord], today: date | None = None) -> list[GoalView]:
    today = today or utc_now_naive().date()
    if not goals:
        return []
    ids = [g.id for g in goals]
    rows = (await session.scalars(select(GoalTargetRecord).where(GoalTargetRecord.goal_id.in_(ids)).order_by(GoalTargetRecord.effective_from, GoalTargetRecord.at))).all()
    by_goal: dict[uuid.UUID, list[GoalTargetRecord]] = {}
    for r in rows:
        by_goal.setdefault(r.goal_id, []).append(r)
    people = await _users(session, {g.owner_user_id for g in goals} | {r.by_id for r in rows if r.by_id})
    motions = {m.id: m.name for m in (await session.scalars(select(MotionRecord))).all()}
    channels = {c.id: c.name for c in (await session.scalars(select(ChannelRecord).where(ChannelRecord.id.in_({g.channel_id for g in goals if g.channel_id})))).all()} if any(g.channel_id for g in goals) else {}
    out = []
    for g in goals:
        history_rows = by_goal.get(g.id, [])
        now = history.target_in_effect([history.TargetRow(r.target, r.effective_from, r.at) for r in history_rows], today)  # in effect today: a target effective from today shows at once; a whole past period is judged by the target at its start
        out.append(GoalView(
            id=g.id, level=g.level, applies_to=motions.get(g.motion_id) or g.category or channels.get(g.channel_id) or "", motion_id=g.motion_id, category=g.category, channel_id=g.channel_id,
            metric=g.metric, metric_label=vocabulary.METRICS.get(g.metric, g.metric), measured=g.measured, measured_label=vocabulary.MEASURED_LABEL.get(g.measured, g.measured), by_date=g.by_date,
            owner=_person(people.get(g.owner_user_id)) or PersonRef(id=g.owner_user_id, name=""), red_below=float(g.red_below), orange_below=float(g.orange_below),
            target=float(now) if now is not None else None, archived=g.archived_at is not None,
            history=[GoalTarget(target=float(r.target), effective_from=r.effective_from, reason=r.reason, by=_person(people.get(r.by_id)), at=r.at) for r in history_rows],
        ))
    return out


async def listing(session: AsyncSession, *, level: str | None = None, owner: uuid.UUID | None = None, applies_to: str | None = None, archived: bool = False) -> list[GoalView]:
    query = select(GoalRecord).where(GoalRecord.archived_at.is_not(None) if archived else GoalRecord.archived_at.is_(None)).order_by(GoalRecord.created_at)
    if level:
        query = query.where(GoalRecord.level == level)
    if owner:
        query = query.where(GoalRecord.owner_user_id == owner)
    found = list((await session.scalars(query)).all())
    shown = await views(session, found)
    return [v for v in shown if not applies_to or v.applies_to.lower() == applies_to.lower()]


async def for_channel(session: AsyncSession, channel_id: uuid.UUID) -> tuple[list[GoalView], list[GoalView]]:
    """The channel's own result goals, and the higher-level goals that count it (its motion's, its category's): the same records the Goals page shows."""
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        raise NotFound("That channel isn't in the plan.")
    own = list((await session.scalars(select(GoalRecord).where(GoalRecord.channel_id == channel_id, GoalRecord.archived_at.is_(None)).order_by(GoalRecord.created_at))).all())
    higher_q = select(GoalRecord).where(GoalRecord.archived_at.is_(None), GoalRecord.level.in_(("motion", "category")))
    category = category_of(channel)
    higher = [g for g in (await session.scalars(higher_q.order_by(GoalRecord.created_at))).all() if g.motion_id == channel.motion_id or (category and g.category == category)]
    return await views(session, own), await views(session, higher)


async def applies_choices(session: AsyncSession) -> dict[str, list[AppliesChoice]]:
    """The 'Applies to' dropdown for each level: the motions (by name), the seven categories, and every channel in the plan (by id, shown by name)."""
    motions = (await session.scalars(select(MotionRecord).order_by(MotionRecord.sort_order, MotionRecord.name))).all()
    channels = (await session.scalars(select(ChannelRecord).order_by(ChannelRecord.name))).all()
    return {
        "motion": [AppliesChoice(value=m.name, label=m.name) for m in motions],
        "category": [AppliesChoice(value=c, label=c) for c in vocabulary.CATEGORIES],
        "channel": [AppliesChoice(value=str(c.id), label=c.name) for c in channels],
    }


async def people(session: AsyncSession) -> list[PersonRef]:
    found = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True)).order_by(UserRecord.name))).all()
    return [PersonRef(id=u.id, name=u.name) for u in found]
