"""My day: everything that's yours to do today, ranked, in your time zone.

Reads only. Acting on an item (completing a task, logging a call, moving a
follow-up, accepting a suggestion) goes through the same writes as the rest
of the app.
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Query
from sqlalchemy import and_, func, or_, select

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.dealcycle.vocabulary import NO_MOMENTUM_STAGES
from gtm.modules.deals.board import board, today_in
from gtm.modules.deals.models import DealRecord
from gtm.modules.deals.filters import DealFilters
from gtm.modules.deals.schemas import DealCard
from gtm.modules.inbox import service as inbox
from gtm.modules.inbox.kinds import SHOWN_ON_MY_DAY
from gtm.modules.myday import no_campaign, ownership, pickup, sources
from gtm.modules.myday.schemas import CatchUp, CloseDate, DayCounts, DealAttention, DueCount, MyDay, PersonOverdue, Ref
from gtm.modules.plan import service as plan
from gtm.modules.tasks import repo
from gtm.modules.tasks.repo import OPEN, tasks
from gtm.platform import workspace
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
    cards = (await board(session, DealFilters(mine_for=me, needs_a_move=True), tz)).items
    ranked = []
    for card in cards:
        # The AE moves the deal. Someone who's only its SDR still has it on Deals, but isn't chased for it here.
        if card.owner and card.owner.id != me:
            continue
        reasons = _reasons(card, now)
        # Reprospect and Marketing leads carry no marker: on those, only a client waiting on us asks for a move.
        if card.stage in NO_MOMENTUM_STAGES:
            reasons = [reason for reason in reasons if reason == "waiting_on_us"]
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


async def _close_dates(session, me: uuid.UUID, tz: str) -> list[CloseDate]:
    """The AE's deals the forecast can't place, as it counts them: an open deal whose close date has passed, or one in a
    stage that shows a close date with none set."""
    stages = await load_stages(session)
    if not stages.order:
        return []
    passed = and_(DealRecord.close_date.is_not(None), DealRecord.close_date < today_in(tz))
    undated = and_(DealRecord.close_date.is_(None), DealRecord.stage.in_(stages.dated))
    rows = (
        await session.execute(
            select(DealRecord, AccountRecord.name)
            .outerjoin(AccountRecord, AccountRecord.id == DealRecord.company_id)
            .where(DealRecord.assigned_to_id == me, DealRecord.pipeline_type == "deal", DealRecord.deleted_at.is_(None), DealRecord.stage.in_(stages.order),
                   or_(passed, undated))  # fmt: skip
            .order_by(DealRecord.close_date.asc().nulls_last(), DealRecord.name)
        )
    ).all()
    return [
        CloseDate(id=d.id, name=d.name, account=Ref(id=d.company_id, name=account) if d.company_id and account else None, stage=d.stage,
                  stage_label=stages.label(d.stage), value=float(d.value) if d.value is not None else None, currency=d.currency_code or "USD",
                  close_date=d.close_date)  # fmt: skip
        for d, account in rows
    ]


@router.get("/count", response_model=DueCount)
async def get_my_day_count(session: DbSession, actor: CurrentActor, tz: str = Query("UTC", max_length=64)) -> DueCount:
    """The sidebar badge: callbacks, sequence steps and tasks due by tonight, as "Do now" lists them."""
    day = local_day(tz)
    since = day.start - CATCH_UP_AFTER
    scope = await ownership.scope(session, actor.user_id, day.now)
    tasks_due = await session.scalar(
        select(func.count()).where(repo.listed(), repo.workable(), scope.tasks(), tasks.c.status == OPEN, tasks.c.due_at >= since, tasks.c.due_at < day.end)
    )
    return DueCount(due_now=(tasks_due or 0) + await sources.followups_between(session, scope, since, day.end))


@router.get("/no-campaign", response_model=no_campaign.NoCampaign)
async def get_no_campaign(session: DbSession, actor: CurrentActor) -> no_campaign.NoCampaign:
    """Accounts this person owns (AE or SDR) with no campaign set up yet, in the workspace they're in: a count, and the Accounts list shows which."""
    return await no_campaign.for_rep(session, actor.user_id)


@router.get("/pickup", response_model=pickup.MyDayPickupCounts)
async def get_pickup(session: DbSession, actor: CurrentActor, tz: str = Query("UTC", max_length=64)) -> pickup.MyDayPickupCounts:
    """Marketing's My day: leads handed to Sales that nobody has touched yet, and how many are past their window. Counts only."""
    if workspace.current(session) != workspace.MARKETING:
        return pickup.MyDayPickupCounts(waiting=0, overdue=0)
    return await pickup.counts(session, local_day(tz).now)


@router.get("/overdue", response_model=list[PersonOverdue])
async def get_overdue(
    session: DbSession,
    actor: CurrentActor,
    tz: str = Query("UTC", max_length=64),
    person: list[uuid.UUID] = Query(default_factory=list, max_length=50, description="Whose; admins may ask for anyone."),
) -> list[PersonOverdue]:
    """Several people's overdue counts, for a team table, without building each person's whole day.

    The same number as ``counts.overdue`` on their My day: open tasks and follow-ups due since a week ago and before now, under the same ownership rules.
    """
    who = list(dict.fromkeys(person)) or [actor.user_id]
    if any(one != actor.user_id for one in who) and not actor.is_admin:
        raise Forbidden("Only admins can open someone else's day.")
    day = local_day(tz)
    since = day.start - CATCH_UP_AFTER
    out = []
    for me in who:
        scope = await ownership.scope(session, me, day.now)
        tasks_over = await session.scalar(select(func.count()).where(repo.listed(), repo.workable(), scope.tasks(), tasks.c.status == OPEN, tasks.c.due_at >= since, tasks.c.due_at < day.now))
        out.append(PersonOverdue(person_id=me, overdue=(tasks_over or 0) + await sources.followups_between(session, scope, since, day.now)))
    return out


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

    # Only the account's own SDR or AE sees its work, and not its prospecting once it's past the demo (spec 53.4).
    scope = await ownership.scope(session, me, day.now)
    mine = (repo.listed(), repo.workable(), scope.tasks(), tasks.c.status == OPEN)
    task_rows = (
        await session.execute(repo.base_query().where(*mine, tasks.c.due_at >= since, tasks.c.due_at < day.end).order_by(*repo.open_order()))
    ).all()
    followups = await sources.followups(session, scope, day, since)
    later_tasks = await session.scalar(select(func.count()).where(*mine, tasks.c.due_at >= day.end, tasks.c.due_at < day.week_end))
    older_tasks, oldest_task = (await session.execute(select(func.count(), func.min(tasks.c.due_at)).where(*mine, tasks.c.due_at < since))).one()
    older_followups, oldest_followup = await sources.followups_before(session, scope, since)
    meetings = await sources.meetings(session, me, day)
    # The sales plan's first meetings; Partnerships' plan comes with its analytics (step 5).
    first_meetings = await plan.waiting_on(session, me) if workspace.current() == workspace.SALES else []
    new_leads = await sources.new_leads(session, me, day)
    replies = await sources.replies(session, me, day)
    alerts = await inbox.to_do(session, me, SHOWN_ON_MY_DAY) if me == actor.user_id and not actor.impersonated_by else []
    due = [row.due_at for row in task_rows] + [f.due_at.replace(tzinfo=None) for f in followups]
    return MyDay(
        person=PersonRef(id=me, name=name),
        date=day.date,
        followups=followups,
        tasks=await repo.to_items(session, actor, task_rows),
        meetings=meetings,
        to_close=await sources.to_close(session, me, day),
        to_link=await sources.to_link(session, me, day),
        first_meetings=first_meetings,
        deals=await _deals(session, me, tz, day.now),
        close_dates=await _close_dates(session, me, tz),
        new_leads=new_leads,
        replies=replies,
        suggestions=await sources.suggestions(session, me, day),
        inbox=await sources.without_doubles(session, alerts, replies=replies, new_leads=new_leads, first_meetings=first_meetings, now=day.now),
        catch_up=CatchUp(tasks=older_tasks, followups=older_followups, oldest=min((at for at in (oldest_task, oldest_followup) if at), default=None)),
        counts=DayCounts(
            overdue=sum(1 for at in due if at < day.now),
            due_today=sum(1 for at in due if at >= day.now),
            meetings=len(meetings),
            upcoming_week=(later_tasks or 0) + await sources.followups_between(session, scope, day.end, day.week_end),
        ),
    )

