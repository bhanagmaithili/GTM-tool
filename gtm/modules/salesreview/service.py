"""One load of the review: the window, each rep's target, the deals most likely to close, the rest of the pipeline and the speed through it.

Section 1 (each rep's activity) is not computed here: the page reads Analytics' own activity answer for the same dates, so its numbers are
exactly Analytics', and their lists open the same way. What this adds is what Analytics doesn't hold: the plan's targets and section 3.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.facts import deal_facts
from gtm.modules.analytics.journey_tables import users
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.analytics.window import Window, analytics_settings, midnight, zone_for
from gtm.modules.deals import stages as pipeline_settings
from gtm.modules.plan import rules, weekly
from gtm.modules.plan.service import context
from gtm.modules.salesreview import likely, pipeline, windows
from gtm.modules.salesreview.schemas import RepTarget, Review, ReviewWindow
from gtm.platform.preferences import get_preference, set_preference
from gtm.platform.types import utc_now_naive

PREFERENCE = "sales_review.window"


def options_for(tab: str) -> tuple[str, ...]:
    return windows.MONTHLY if tab == "monthly" else windows.WEEKLY


async def remembered(session: AsyncSession, user_id, tab: str) -> str:
    saved = await get_preference(session, user_id, f"{PREFERENCE}.{tab}")
    return saved if isinstance(saved, str) and saved in options_for(tab) else (windows.DEFAULT_MONTHLY if tab == "monthly" else windows.DEFAULT_WEEKLY)


async def remember(session: AsyncSession, user_id, tab: str, kind: str) -> None:
    await set_preference(session, user_id, f"{PREFERENCE}.{tab}", kind)


def _window(days: windows.Days, tz: ZoneInfo, now: datetime) -> Window:
    end = midnight(days.end + timedelta(days=1), tz)
    return Window(midnight(days.start, tz), min(end, now))


async def targets(session: AsyncSession, days: windows.Days, tab: str) -> list[RepTarget]:
    """Each measured rep's qualified-meeting target for the window's week (weekly) or month (monthly), from the Sales Plan (R17's ``weekly_line`` figures)."""
    if tab == "weekly":
        team = await weekly.weekly_team(session, days.end)
        out = [RepTarget(user_id=line.person.id, plan_role=line.plan_role, target=line.target, per="week", count=line.count if days.kind == "last_week" else None)
               for pod in team.pods for line in pod.lines]  # fmt: skip
        return out
    ctx, _ = await context(session, days.end)
    people = await rules.measured(session)
    return [RepTarget(user_id=person.user_id, plan_role=person.plan_role, per="month",
                      target=ctx.settings.ae.activity.qualified_first_meetings if person.plan_role == "ae" else ctx.settings.sdr.activity.qualified_meetings) for person in people.values()]  # fmt: skip


async def review(session: AsyncSession, user_id, tab: str, kind: str | None, tz_name: str | None = None) -> Review:
    chosen = kind or await remembered(session, user_id, tab)
    if chosen not in options_for(tab):
        chosen = windows.DEFAULT_MONTHLY if tab == "monthly" else windows.DEFAULT_WEEKLY
    tz = zone_for(await analytics_settings(session), tz_name)
    now = utc_now_naive()
    days = windows.of(chosen, now.replace(tzinfo=timezone.utc).astimezone(tz).date())
    window = _window(days, tz, now)
    stages = await load_stages(session)
    settings = await pipeline_settings.load(session)
    facts = await deal_facts(session, stages, reps=[], geographies=set())
    names = dict((await session.execute(select(users.c.id, users.c.name))).all())
    notes = [f"Days are counted in your time zone ({tz.key}), so Last 7 days ends today where you are. Analytics and the other screens count days in the workspace's zone.",
             "A stall limit set in business days is shown in calendar days (two more for every five); holidays are not treated specially."]
    return Review(
        window=ReviewWindow(kind=chosen, label=days.label, tz=tz.key, start=days.start, end=days.end, options=[(option, windows.LABELS[option]) for option in options_for(tab)], remembered=chosen),
        targets=await targets(session, days, tab), likely=await likely.likely(session, facts, stages, now),
        pipeline=await pipeline.per_ae(session, facts, stages, settings.stall_threshold, window, now), speed=pipeline.speed(facts, window, names), notes=notes,
    )  # fmt: skip
