"""An SDR's month on the plan: points from qualified first meetings, the activity behind the gate, and the quarter."""
from __future__ import annotations

import uuid
from datetime import date

from gtm.modules.plan import lists
from gtm.modules.plan.help import DEFINITIONS
from gtm.modules.plan.activity import Activity
from gtm.modules.plan.calendar import Span, business_days, month_of, months_in, months_of, quarter_of
from gtm.modules.plan.first_meetings import Context, in_month
from gtm.modules.plan.quotas import SDR_POINTS, Quotas
from gtm.modules.plan.schemas import FirstMeeting, Measure, PlanSettings, SdrCard


def _percent(value: float, target: float | None) -> float | None:
    return round(100 * value / target, 1) if target else None


def measure(key: str, label: str, value: float, target: float | None, unit: str = "count", tracked: bool = True) -> Measure:
    return Measure(key=key, label=label, value=value, target=target, percent=_percent(value, target), unit=unit, tracked=tracked, help=DEFINITIONS.get(key, ""))  # type: ignore[arg-type]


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


def card(ctx: Context, user_id: uuid.UUID, starts_on: date | None, day: date, meetings: list[FirstMeeting], activity: Activity, period: str = "month") -> SdrCard:
    rules = ctx.settings
    month = month_of(day)
    _, quarter = quarter_of(day, rules.fiscal_year_start_month)
    points = sum(m.points or 0 for m in lists.sdr_meetings("counted", meetings, user_id, month, ctx))
    pending = lists.points_of("pending", lists.sdr_meetings("pending", meetings, user_id, month, ctx), rules) or 0
    pending_meetings = len(lists.sdr_meetings("pending", meetings, user_id, month, ctx))
    quarter_pending_meetings = len(lists.sdr_meetings("pending", meetings, user_id, quarter, ctx))
    quarter_pending = lists.points_of("pending", lists.sdr_meetings("pending", meetings, user_id, quarter, ctx), rules) or 0
    quota = quota_for(rules, starts_on, month, ctx.quotas, user_id)
    attainment = round(100 * points / quota, 1) if quota else 0.0
    elapsed = business_days(month.start, min(ctx.today, month.end)) if ctx.today >= month.start else 0
    total_days = business_days(month.start, month.end) or 1

    quarter_points = sum(m.points or 0 for m in lists.sdr_meetings("counted", meetings, user_id, quarter, ctx))
    quarter_quota = sum(quota_for(rules, starts_on, m, ctx.quotas, user_id) for m in months_of(quarter))

    targets = rules.sdr.activity
    scale = len(months_of(quarter)) if period == "quarter" else 1
    span = quarter if period == "quarter" else month
    activity_measures = [
        measure("touches", "Touches (email, calls, LinkedIn)", activity.touches(user_id), targets.touches * scale),
        measure("dials", "Call dials", activity.calls[user_id], targets.dials * scale),
        measure("qualified_meetings", "Qualified meetings held", len(lists.sdr_meetings("counted", meetings, user_id, span, ctx)), targets.qualified_meetings * scale),
        # Parts of the touches, and who answered: no target, so the gate leaves them out; each opens its list (the same pass as the Activity tab).
        measure("emails", "Emails sent (as the Activity tab counts them)", activity.activity_emails[user_id], None),
        measure("linkedin", "LinkedIn connects and messages (as the Activity tab counts them)", activity.activity_social[user_id], None),
        measure("responded", "People who answered (call, email or LinkedIn)", activity.responded[user_id], None),
    ]
    return SdrCard(
        period="quarter" if period == "quarter" else "month", window_start=span.start, window_end=span.end, month_label=month.label, points=points, pending_points=pending, pending_meetings=pending_meetings, quarter_pending_meetings=quarter_pending_meetings, quarter_pending_points=quarter_pending, quota=quota, attainment=attainment,
        band=max((b for b in rules.sdr.bands if attainment >= b), default=None), expected_by_now=round(quota * elapsed / total_days, 1),
        quarter_label=quarter.label, quarter_points=quarter_points, quarter_quota=quarter_quota,
        quarter_attainment=round(100 * quarter_points / quarter_quota, 1) if quarter_quota else 0.0,
        activity=activity_measures, gate_met=gate(activity_measures, rules.sdr.activity_gate, rules.gate_rule),
        ramp=quota != rules.sdr.monthly_points, meetings=[m for m in meetings if m.sdr and m.sdr.id == user_id and in_month(m, span.start, span.end, ctx.tz)],
    )  # fmt: skip
