"""An SDR's month on the plan: points from qualified first meetings, the activity behind the gate, and the quarter."""
from __future__ import annotations

import uuid
from datetime import date

from gtm.modules.plan.activity import Activity
from gtm.modules.plan.calendar import Span, business_days, month_of, months_in, months_of, quarter_of
from gtm.modules.plan.first_meetings import Context, in_month
from gtm.modules.plan.quotas import SDR_POINTS, Quotas
from gtm.modules.plan.schemas import FirstMeeting, Measure, PlanSettings, SdrCard


def _percent(value: float, target: float | None) -> float | None:
    return round(100 * value / target, 1) if target else None


def measure(key: str, label: str, value: float, target: float | None, unit: str = "count", tracked: bool = True) -> Measure:
    return Measure(key=key, label=label, value=value, target=target, percent=_percent(value, target), unit=unit, tracked=tracked)  # type: ignore[arg-type]


def gate(measures: list[Measure], line: int, rule: str) -> bool:
    """Each target at the line, or their average; a target the CRM can't measure doesn't count either way."""
    scored = [min(m.percent, 100.0) for m in measures if m.tracked and m.percent is not None]
    if not scored:
        return False
    return all(p >= line for p in scored) if rule == "each" else sum(scored) / len(scored) >= line


def quota_for(settings: PlanSettings, starts_on: date | None, month: Span, quotas: Quotas | None = None, user_id: uuid.UUID | None = None) -> int:
    """The points for a month: the person's own row, the ramp, the role's row for the month, then the plan's default."""
    if quotas and (own := quotas.person(SDR_POINTS, month.start, user_id)) is not None:
        return round(own)
    tenure = months_in(starts_on, month.start)
    if tenure is not None and 1 <= tenure <= settings.sdr.ramp_months:
        return settings.sdr.ramp_points
    if quotas and (role := quotas.role(SDR_POINTS, month.start)) is not None:
        return round(role)
    return settings.sdr.monthly_points


def _mine(meetings: list[FirstMeeting], user_id: uuid.UUID, span: Span, ctx: Context) -> list[FirstMeeting]:
    return [m for m in meetings if m.sdr and m.sdr.id == user_id and in_month(m, span.start, span.end, ctx.tz)]


def card(ctx: Context, user_id: uuid.UUID, starts_on: date | None, day: date, meetings: list[FirstMeeting], activity: Activity, period: str = "month", scored_recorded: bool = True) -> SdrCard:
    rules = ctx.settings
    month = month_of(day)
    _, quarter = quarter_of(day, rules.fiscal_year_start_month)
    mine = _mine(meetings, user_id, month, ctx)
    points = sum(m.points or 0 for m in mine if m.counted)
    pending = sum(rules.points_for(m.motion) or 0 for m in mine if m.status == "waiting" and not m.inbound)
    quota = quota_for(rules, starts_on, month, ctx.quotas, user_id)
    attainment = round(100 * points / quota, 1) if quota else 0.0
    elapsed = business_days(month.start, min(ctx.today, month.end)) if ctx.today >= month.start else 0
    total_days = business_days(month.start, month.end) or 1

    quarter_points = sum(m.points or 0 for m in _mine(meetings, user_id, quarter, ctx) if m.counted)
    quarter_quota = sum(quota_for(rules, starts_on, m, ctx.quotas, user_id) for m in months_of(quarter))

    targets = rules.sdr.activity
    scale = len(months_of(quarter)) if period == "quarter" else 1
    in_span = mine if period != "quarter" else _mine(meetings, user_id, quarter, ctx)
    activity_measures = [
        measure("accounts_scored", "Accounts researched and scored", activity.accounts_scored[user_id], targets.accounts_scored * scale,
                tracked=scored_recorded),  # untracked until the CRM records who scored accounts, so it is neither shown as 0 nor held against anyone
        measure("touches", "Touches (email, calls, LinkedIn, WhatsApp)", activity.touches(user_id), targets.touches * scale),
        measure("dials", "Call dials", activity.calls[user_id], targets.dials * scale),
        measure("qualified_meetings", "Qualified meetings held", sum(1 for m in in_span if m.counted), targets.qualified_meetings * scale),
    ]
    return SdrCard(
        period="quarter" if period == "quarter" else "month", month_label=month.label, points=points, pending_points=pending, quota=quota, attainment=attainment,
        band=max((b for b in rules.sdr.bands if attainment >= b), default=None), expected_by_now=round(quota * elapsed / total_days, 1),
        quarter_label=quarter.label, quarter_points=quarter_points, quarter_quota=quarter_quota,
        quarter_attainment=round(100 * quarter_points / quarter_quota, 1) if quarter_quota else 0.0,
        activity=activity_measures, gate_met=gate(activity_measures, rules.sdr.activity_gate, rules.gate_rule),
        ramp=quota != rules.sdr.monthly_points, meetings=mine,
    )  # fmt: skip
