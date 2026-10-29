"""My day: everything that's yours to do today, ranked, in your time zone.

Reads only. Acting on an item (completing a task, logging a call, moving a
follow-up, accepting a suggestion) goes through the same writes as the rest
of the app.
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from gtm.modules.deals.board import board
from gtm.modules.deals.filters import DealFilters
from gtm.modules.deals.schemas import DealCard
from gtm.modules.myday import sources
from gtm.modules.myday.schemas import CatchUp, DayCounts, DealAttention, DueCount, MyDay, Ref
from gtm.modules.plan import service as plan
from gtm.modules.tasks import repo
from gtm.modules.tasks.repo import OPEN, tasks
from gtm.platform.auth import CurrentActor
from gtm.platform.clock import local_day
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

router = APIRouter(prefix="/my-day", tags=["my day"])

STALE = timedelta(days=14)
# Work overdue longer than this leaves "Do now" for the catch-up panel: a week-old
# miss still belongs to today's list, a two-month-old one would bury it.
CATCH_UP_AFTER = timedelta(days=7)
REASON_ORDER = ("waiting_on_us", "next_step_overdue", "no_next_step", "stalled", "no_touch", "no_contact")
DEALS_SHOWN = 15


def _reasons(card: DealCard, now) -> list[str]:
    found = []
    if card.engagement and card.engagement.state == "waiting_on_us":
        found.append("waiting_on_us")
    if card.next_step_due_at and card.next_step_due_at.replace(tzinfo=None) < now:
        found.append("next_step_overdue")
    if not (card.next_step or "").strip():
        found.append("no_next_step")
    if card.stalled:
        found.append("stalled")
    touched = card.engagement.last_touch_at if card.engagement else None
    booked = bool(card.engagement and card.engagement.next_meeting)
    if not booked and (touched is None or now - touched.replace(tzinfo=None) >= STALE):
        found.append("no_touch")
    if card.contact_count == 0:
        found.append("no_contact")
    return found


async def _deals(session, me: uuid.UUID, tz: str, now) -> list[DealAttention]:
    cards = (await board(session, DealFilters(mine_for=me, needs_attention=True), tz)).items
    ranked = []
    for card in cards:
        reasons = _reasons(card, now)
        if reasons:
            ranked.append((min(REASON_ORDER.index(r) for r in reasons), card, reasons))
    ranked.sort(key=lambda item: (item[0], -(item[1].value or 0)))
    return [
        DealAttention(
            id=card.id, name=card.name, account=Ref(id=card.account.id, name=card.account.name) if card.account else None,
            stage=card.stage, value=card.value, currency=card.currency, reasons=reasons, next_step=card.next_step,
            next_step_due_at=card.next_step_due_at, days_in_stage=card.days_in_stage,
        )  # fmt: skip
        for _, card, reasons in ranked[:DEALS_SHOWN]
    ]


@router.get("/count", response_model=DueCount)
async def get_my_day_count(session: DbSession, actor: CurrentActor, tz: str = Query("UTC", max_length=64)) -> DueCount:
    """The sidebar badge: callbacks, sequence steps and tasks due by tonight, as "Do now" lists them."""
    day = local_day(tz)
    since = day.start - CATCH_UP_AFTER
    tasks_due = await session.scalar(
        select(func.count()).where(repo.listed(), tasks.c.assigned_to_id == actor.user_id, tasks.c.status == OPEN, tasks.c.due_at >= since, tasks.c.due_at < day.end)
    )
    return DueCount(due_now=(tasks_due or 0) + await sources.followups_between(session, actor.user_id, since, day.end))


@router.get("", response_model=MyDay)
async def get_my_day(
    session: DbSession,
    actor: CurrentActor,
    tz: str = Query("UTC", max_length=64, description="Your time zone: today starts at your midnight."),
    person: uuid.UUID | None = Query(None, description="Admins: open a teammate's day (to coach, or cover for them)."),
) -> MyDay:
    me = person or actor.user_id
    if me != actor.user_id and not actor.is_admin:
        raise Forbidden("Only admins can open someone else's day.")
    day = local_day(tz)
    since = day.start - CATCH_UP_AFTER
    name = await session.scalar(select(UserRecord.name).where(UserRecord.id == me)) or "You"

    mine = (repo.listed(), tasks.c.assigned_to_id == me, tasks.c.status == OPEN)
    task_rows = (
        await session.execute(repo.base_query().where(*mine, tasks.c.due_at >= since, tasks.c.due_at < day.end).order_by(*repo.open_order()))
    ).all()
    followups = await sources.followups(session, me, day, since)
    later_tasks = await session.scalar(select(func.count()).where(*mine, tasks.c.due_at >= day.end, tasks.c.due_at < day.week_end))
    older_tasks, oldest_task = (await session.execute(select(func.count(), func.min(tasks.c.due_at)).where(*mine, tasks.c.due_at < since))).one()
    older_followups, oldest_followup = await sources.followups_before(session, me, since)
    meetings = await sources.meetings(session, me, day)
    due = [row.due_at for row in task_rows] + [f.due_at.replace(tzinfo=None) for f in followups]
    return MyDay(
        person=PersonRef(id=me, name=name),
        date=day.date,
        followups=followups,
        tasks=await repo.to_items(session, actor, task_rows),
        meetings=meetings,
        to_close=await sources.to_close(session, me, day),
        first_meetings=await plan.waiting_on(session, me),
        deals=await _deals(session, me, tz, day.now),
        new_leads=await sources.new_leads(session, me, day),
        replies=await sources.replies(session, me, day),
        suggestions=await sources.suggestions(session, me, day),
        catch_up=CatchUp(tasks=older_tasks, followups=older_followups, oldest=min((at for at in (oldest_task, oldest_followup) if at), default=None)),
        counts=DayCounts(
            overdue=sum(1 for at in due if at < day.now),
            due_today=sum(1 for at in due if at >= day.now),
            meetings=len(meetings),
            upcoming_week=(later_tasks or 0) + await sources.followups_between(session, me, day.end, day.week_end),
        ),
    )

