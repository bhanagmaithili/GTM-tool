"""The weekly qualified-meeting target (R17, Rakesh 14 Nov 2026): the plan's monthly target over four, rounded up, for the Monday-to-Sunday week.

No new setting: AE ``qualified_first_meetings`` 16 a month is 4 a week, SDR ``qualified_meetings`` 10 is 3. The count is the plan's own (the lists
behind the monthly figures, over a week's span), so the figure, its list and its link agree. The plan in force on the week's Monday sets the target.
``weekly_line`` is the one public function: the Weekly Sales Review Dashboard (R16) reads the same number from it.
"""
from __future__ import annotations

import math
import uuid
from datetime import date

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.plan import lists, rules, service
from gtm.modules.plan.calendar import Span, week_of
from gtm.modules.plan.first_meetings import Context
from gtm.modules.plan.models import PlanPersonRecord
from gtm.modules.plan.schemas import FirstMeeting, PlanRole
from gtm.modules.reports import settings as report_settings
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

PODS = ("us", "india")


def weekly_target(monthly: int) -> int:
    """A month's target over four weeks, rounded up (10 a month is 3 a week)."""
    return math.ceil(monthly / 4) if monthly > 0 else 0


class WeeklyLine(BaseModel):
    person: PersonRef
    plan_role: PlanRole
    week_label: str
    week_start: date
    week_end: date
    count: int = Field(description="Qualified first meetings held this week: the AE's own for an AE, those the SDR sourced for an SDR.")
    target: int = Field(description="The plan's monthly target over four, rounded up.")
    remaining: int
    days_left: int = Field(description="Days of the week still to come after today; 0 once the week is over.")
    met: bool
    list_kind: str = Field(description="The plan list behind the count, for the Meetings page (plan_period=week).")


class WeeklyPod(BaseModel):
    key: str
    label: str
    count: int
    target: int
    lines: list[WeeklyLine]


class WeeklyTeam(BaseModel):
    week_label: str
    week_start: date
    week_end: date
    pods: list[WeeklyPod]
    count: int = Field(description="Every AE's qualified first meetings this week.")
    target: int = Field(description="Every AE's weekly target added up. SDRs are listed but add nothing here: delivery is the AE's.")


def _line(ctx: Context, meetings: list[FirstMeeting], person: PersonRef, role: str, span: Span) -> WeeklyLine:
    if role == "ae":
        kind, picked, monthly = "qualified", lists.ae_meetings("qualified", meetings, person.id, span, ctx), ctx.settings.ae.activity.qualified_first_meetings
    else:
        kind, picked, monthly = "counted", lists.sdr_meetings("counted", meetings, person.id, span, ctx), ctx.settings.sdr.activity.qualified_meetings
    target, count = weekly_target(monthly), len(picked)
    ahead = max(0, (span.end - ctx.today).days) if ctx.today >= span.start else 7
    return WeeklyLine(person=person, plan_role=role, week_label=span.label, week_start=span.start, week_end=span.end, count=count, target=target,
                      remaining=max(0, target - count), days_left=ahead, met=bool(target) and count >= target, list_kind=kind)  # type: ignore[arg-type]


async def _load(session: AsyncSession, day: date | None) -> tuple[Context, list[FirstMeeting], Span]:
    """The plan in force on the week's Monday and the first meetings, loaded once."""
    ctx, _ = await service.context(session, day)
    span = week_of(day or ctx.today)
    ctx, since = await service.context(session, span.start)
    return ctx, await service.first_meetings(session, ctx, since), span


async def weekly_line(session: AsyncSession, user_id: uuid.UUID, day: date | None = None) -> WeeklyLine | None:
    """One person's week against the plan's weekly target, or None when the plan doesn't measure them."""
    person = await session.get(PlanPersonRecord, user_id)
    user = await session.get(UserRecord, user_id)
    if person is None or not person.active or user is None:
        return None
    ctx, meetings, span = await _load(session, day)
    return _line(ctx, meetings, PersonRef(id=user.id, name=user.name or user.email), person.plan_role, span)


async def weekly_team(session: AsyncSession, day: date | None = None) -> WeeklyTeam:
    """Everyone the plan measures, by pod (the report rosters), with each pod's total. Anyone on no roster is in 'No pod'."""
    ctx, meetings, span = await _load(session, day)
    people = list((await rules.measured(session)).values())
    users = {u.id: u for u in (await session.execute(select(UserRecord).where(UserRecord.id.in_([p.user_id for p in people])))).scalars().all()}
    lines = {p.user_id: _line(ctx, meetings, PersonRef(id=p.user_id, name=users[p.user_id].name or users[p.user_id].email), p.plan_role, span) for p in people if p.user_id in users}
    placed: set[uuid.UUID] = set()
    pods: list[WeeklyPod] = []
    for key in PODS:
        label, members = await report_settings.roster(session, key)
        mine = [lines[m.user_id] for m in members if m.user_id in lines and m.user_id not in placed]
        placed.update(line.person.id for line in mine)
        if mine:
            pods.append(_pod(key, label, mine))
    rest = [line for uid, line in lines.items() if uid not in placed]
    if rest:
        pods.append(_pod("none", "No pod", rest))
    aes = [line for line in lines.values() if line.plan_role == "ae"]
    return WeeklyTeam(week_label=span.label, week_start=span.start, week_end=span.end, pods=pods, count=sum(a.count for a in aes), target=sum(a.target for a in aes))


def _pod(key: str, label: str, mine: list[WeeklyLine]) -> WeeklyPod:
    """A pod's total is its AEs': an SDR's meeting is the AE's to deliver, so it is listed but not added twice."""
    ordered = sorted(mine, key=lambda line: (line.plan_role != "ae", line.person.name.lower()))
    aes = [line for line in ordered if line.plan_role == "ae"]
    return WeeklyPod(key=key, label=label, count=sum(a.count for a in aes), target=sum(a.target for a in aes), lines=ordered)
