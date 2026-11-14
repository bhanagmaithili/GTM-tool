"""Putting a scorecard together: the plan in force, the first meetings, and each person's activity, loaded once per request."""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.window import analytics_settings, midnight, zone
from gtm.modules.plan import activity as activity_counts
from gtm.modules.plan import ae, lists, quotas, rules, sdr
from gtm.modules.plan.calendar import Span, fiscal_year_of, month_of, next_quarter, quarter_of, week_of
from gtm.modules.plan.first_meetings import Context
from gtm.modules.plan.first_meetings import load as load_first_meetings
from gtm.modules.plan.models import PlanPersonRecord
from gtm.modules.plan.schemas import FirstMeeting, Scorecard, TeamPlan
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef


async def context(session: AsyncSession, day: date | None = None) -> tuple[Context, datetime]:
    """The plan in force on ``day`` (today in the workspace's time zone by default), and when first meetings start counting."""
    tz = zone(await analytics_settings(session))
    today = datetime.now(UTC).astimezone(tz).date()
    on = day or today
    _, settings = await rules.in_force(session, on)
    floor = await rules.first_effective(session) or fiscal_year_of(on, settings.fiscal_year_start_month).start
    # A year back covers the re-earn window for meetings early in the plan.
    since = midnight(min(floor, fiscal_year_of(on, settings.fiscal_year_start_month).start) - timedelta(days=365), tz)
    return Context(settings=settings, tz=tz, today=today, quotas=await quotas.load(session)), since


def span_of(ctx: Context, day: date, period: str) -> Span:
    """The month or the quarter holding ``day``: what a scorecard's figures cover, and what the pages its figures open are filtered to."""
    if period == "week":
        return week_of(day)
    return quarter_of(day, ctx.settings.fiscal_year_start_month)[1] if period == "quarter" else month_of(day)


async def first_meetings(session: AsyncSession, ctx: Context, since: datetime) -> list[FirstMeeting]:
    """Every first meeting the plan counts, from the day the plan began."""
    floor = await rules.first_effective(session)
    return [m for m in await load_first_meetings(session, ctx, since) if floor is None or m.at.date() >= floor]


def bounds(ctx: Context, on: date, period: str) -> tuple[datetime, datetime]:
    """[start, end) of the month or fiscal quarter holding ``on``, midnight to midnight in the workspace's zone, as naive UTC: what a card's activity counts."""
    _, quarter = quarter_of(on, ctx.settings.fiscal_year_start_month)
    span = quarter if period == "quarter" else month_of(on)
    return midnight(span.start, ctx.tz), midnight(span.end + timedelta(days=1), ctx.tz)


async def scorecards(session: AsyncSession, people: list[PlanPersonRecord], day: date | None = None,
                     period: str = "month") -> tuple[list[Scorecard], list[FirstMeeting], Context]:  # fmt: skip
    ctx, since = await context(session, day)
    on = day or ctx.today
    meetings = await first_meetings(session, ctx, since)
    month_lo, month_hi = bounds(ctx, on, period)
    users = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_([p.user_id for p in people])))).all()}
    cards: list[Scorecard] = []
    sdrs = [p for p in people if p.plan_role == "sdr"]
    aes = [p for p in people if p.plan_role == "ae"]
    counts = await activity_counts.load(session, month_lo, month_hi) if sdrs else None
    if aes:
        year = fiscal_year_of(on, ctx.settings.fiscal_year_start_month)
        won = await ae.won_deals(session, ctx.settings, year)
        open_rows, new_rows = await ae.pipeline_rows(session, ctx.settings, month_lo, month_hi)
        new_by: dict[uuid.UUID, float] = {}
        for owner, _, amount in new_rows:
            new_by[owner] = new_by.get(owner, 0.0) + amount
        this_quarter, upcoming = quarter_of(on, ctx.settings.fiscal_year_start_month)[1], next_quarter(on, ctx.settings.fiscal_year_start_month)[1]
        buckets = lists.pipeline_by_bucket(open_rows, this_quarter, upcoming)
        held = await ae.follow_ups(session, ctx.settings, month_lo, month_hi)
        roi_recorded = await ae.roi_ever_recorded(session)
    for person in people:
        user = users.get(person.user_id)
        if user is None:
            continue
        ref = PersonRef(id=user.id, name=user.name or user.email)
        if person.plan_role == "sdr" and counts is not None:
            cards.append(Scorecard(person=ref, plan_role="sdr", start_date_needed=person.starts_on is None, ae=None,
                                   sdr=sdr.card(ctx, user.id, person.starts_on, on, meetings, counts, period)))  # fmt: skip
        elif person.plan_role == "ae":
            cards.append(Scorecard(person=ref, plan_role="ae", sdr=None, start_date_needed=person.starts_on is None, ae=ae.card(
                ctx, user.id, person.starts_on, on, meetings, won.get(user.id, []), buckets.get(user.id, {}), new_by.get(user.id, 0.0),
                held.get(user.id, ae.Held()), "quarter" if period == "quarter" else "month", roi_recorded)))  # fmt: skip
    return cards, meetings, ctx


async def waiting_on(session: AsyncSession, user_id: uuid.UUID) -> list[FirstMeeting]:
    """Held first meetings waiting on this person's call (they're the meeting's AE), oldest first, as the plan counts them.

    Whoever decides sees them, on the plan or not: an SDR's points wait on the call either way.
    """
    ctx, since = await context(session)
    floor = await rules.first_effective(session)
    return [m for m in await load_first_meetings(session, ctx, since)
            if m.status == "waiting" and m.ae is not None and m.ae.id == user_id and (floor is None or m.at.date() >= floor)]  # fmt: skip


async def for_person(session: AsyncSession, user_id: uuid.UUID, day: date | None = None, period: str | None = None) -> Scorecard:
    person = await session.get(PlanPersonRecord, user_id)
    if person is None or not person.active:
        user = await session.get(UserRecord, user_id)
        name = (user.name or user.email) if user else "Teammate"
        return Scorecard(person=PersonRef(id=user_id, name=name), plan_role=None, sdr=None, ae=None, start_date_needed=False)
    cards, _, _ = await scorecards(session, [person], day, period or "month")
    return cards[0] if cards else Scorecard(person=PersonRef(id=user_id, name="Teammate"), plan_role=None, sdr=None, ae=None, start_date_needed=False)


async def team(session: AsyncSession, day: date | None = None, period: str = "month") -> TeamPlan:
    people = list((await rules.measured(session)).values())
    cards, meetings, ctx = await scorecards(session, people, day, period)
    on = day or ctx.today
    order = {"sdr": 0, "ae": 1}
    cards.sort(key=lambda c: (order.get(c.plan_role or "", 2), c.person.name.lower()))
    _, quarter = quarter_of(on, ctx.settings.fiscal_year_start_month)
    return TeamPlan(showing="quarter" if period == "quarter" else "month", month_label=month_of(on).label, quarter_label=quarter.label, cards=cards, waiting=[m for m in meetings if m.status == "waiting"])


async def default_period(session: AsyncSession, user_id: uuid.UUID) -> str:
    """What a scorecard opens on: an AE's quarter, an SDR's month."""
    person = await session.get(PlanPersonRecord, user_id)
    return "quarter" if person is not None and person.active and person.plan_role == "ae" else "month"
