"""Attainment for a fiscal quarter, per AE and for the team, as the Head of Sales reads it (John's definitions, 2026-10-29):

- Quota attainment: first-year ACV won in the quarter against the quarter's quota. A $250K quota with $400K closed is 160%.
- Pipeline coverage: open qualified pipeline against the pipeline goal, the quota times the plan's coverage multiple (3x).
  A $250K quota makes a $750K goal, so $500K of qualified pipeline is 66% coverage.

Same numbers as the sales plan: ramp-aware quotas, won deals at first-year ACV in USD, founder-closed deals uncredited, and
"qualified" is the plan's qualified stages. Pipeline is what's open today, so a past quarter shows attainment only.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals import stages as deal_stages
from gtm.modules.plan import ae, rules, service
from gtm.modules.plan.calendar import Span, fiscal_year_of, quarter_of
from gtm.modules.plan.schemas import Attainment, AttainmentDeal, AttainmentRow
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef


def shifted(day: date, start_month: int, offset: int) -> tuple[int, Span]:
    """The fiscal quarter ``offset`` quarters from the one holding ``day``."""
    index, quarter = quarter_of(day, start_month)
    for _ in range(abs(offset)):
        index, quarter = quarter_of(quarter.end + timedelta(days=1) if offset > 0 else quarter.start - timedelta(days=1), start_month)
    return index, quarter


def _percent(part: float, whole: float) -> float | None:
    return round(100 * part / whole, 1) if whole else None


async def report(session: AsyncSession, offset: int = 0, only: set[uuid.UUID] | None = None) -> Attainment:
    """``only``: the AEs to include (everyone on the plan as an AE when None)."""
    ctx, _ = await service.context(session)
    settings = ctx.settings
    index, quarter = shifted(ctx.today, settings.fiscal_year_start_month, offset)
    current = quarter.contains(ctx.today)
    past = quarter.end < ctx.today
    people = [p for p in (await rules.measured(session)).values() if p.plan_role == "ae" and (only is None or p.user_id in only)]
    users = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_([p.user_id for p in people])))).all()}
    won = await ae.won_deals(session, settings, fiscal_year_of(quarter.start, settings.fiscal_year_start_month))
    open_deals = {} if past else await ae.open_qualified(session, settings)
    pipeline_settings = await deal_stages.load(session)
    multiple = settings.ae.pipeline.coverage

    rows: list[AttainmentRow] = []
    for person in people:
        user = users.get(person.user_id)
        if user is None:
            continue
        quota = ae.quarter_quota(settings, person.starts_on, index, quarter, ctx.quotas, person.user_id)
        closed = [w for w in won.get(user.id, []) if w.founder_role != "closed" and w.won_on and quarter.contains(w.won_on)]
        booked = round(sum(w.acv_usd for w in closed), 2)
        # A quarter's pipeline is the open qualified deals whose close date falls in it (a deal with no close date is in none).
        deals = [d for d in open_deals.get(user.id, []) if d["close_date"] is not None and quarter.contains(d["close_date"])]
        pipeline = round(sum(d["acv_usd"] for d in deals), 2)
        goal = round(quota * multiple, 2)
        rows.append(AttainmentRow(
            person=PersonRef(id=user.id, name=user.name or user.email), quota=quota, closed=booked, attainment=_percent(booked, quota),
            pipeline=None if past else pipeline, pipeline_goal=goal, coverage=None if past else _percent(pipeline, goal),
            ramp=ae.ramp_label(settings, person.starts_on, quarter.start),
            won=[AttainmentDeal(id=w.id, name=w.name, account=w.account, amount=w.acv_usd, stage=None, on=w.won_on) for w in closed],
            open=[AttainmentDeal(id=d["id"], name=d["name"], account=d["account"], amount=d["acv_usd"], stage=pipeline_settings.label(d["stage"]),
                                 on=d["close_date"]) for d in deals],
        ))  # fmt: skip
    rows.sort(key=lambda r: (-(r.attainment or 0), r.person.name.lower()))
    quota = sum(r.quota for r in rows)
    closed = round(sum(r.closed for r in rows), 2)
    pipeline = None if past else round(sum(r.pipeline or 0 for r in rows), 2)
    goal = round(quota * multiple, 2)
    return Attainment(
        quarter_label=quarter.label, starts=quarter.start, ends=quarter.end, offset=offset, current=current, past=past,
        coverage_multiple=multiple, qualified_stages=[pipeline_settings.label(s) for s in settings.qualified_stages],
        quota=quota, closed=closed, attainment=_percent(closed, quota), pipeline=pipeline, pipeline_goal=goal,
        coverage=None if pipeline is None else _percent(pipeline, goal), rows=rows,
    )  # fmt: skip
