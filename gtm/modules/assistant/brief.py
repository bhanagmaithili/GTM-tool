"""Where the person stands, handed to Zippy at the start of a conversation so it knows their work before they ask.

Built from the CRM with plain queries (no AI, no cost) and shaped by role: an SDR's day and points, an AE's deals and
quota, the team's attainment and risks for the Head of Sales and the owners, inbound for marketing. Record links are
included so Zippy can open anything with its tools. It goes in the first turn's note, not the system prompt, so the
cached prefix stays the same for everyone in the role; later turns replay it from the conversation.
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import api as analytics
from gtm.modules.assistant.profiles import BY_ROLE
from gtm.modules.marketing import api as marketing
from gtm.modules.myday import api as myday
from gtm.modules.plan import attainment
from gtm.modules.plan import service as plan_service
from gtm.platform.auth import Actor

logger = logging.getLogger(__name__)
TEAM = {"sales_head", "manager", "super"}
TOP = 6


def money(value: float | None) -> str:
    amount = float(value or 0)
    return f"${amount / 1_000_000:.2f}M" if amount >= 1_000_000 else f"${amount / 1000:.0f}K" if amount >= 1000 else f"${amount:.0f}"


def pct(value: float | None) -> str:
    return "—" if value is None else f"{round(value)}%"


async def _day(session: AsyncSession, actor: Actor, tz: str) -> list[str]:
    d = await myday.get_my_day(session, actor, tz=tz, person=None)
    c = d.counts
    lines = [f"Their day: {c.overdue} overdue, {c.due_today} due today, {c.meetings} meetings today, {c.upcoming_week} more due this week."]
    if d.meetings:
        lines.append("Meetings today: " + "; ".join(f"[{m.title}](/meetings/{m.id}) at {m.at:%H:%M} UTC" for m in d.meetings[:TOP]) + ".")
    if d.to_close:
        lines.append(f"{len(d.to_close)} of their meetings from the last six weeks have no outcome logged.")
    if d.followups:
        lines.append(f"{len(d.followups)} follow-ups due: " + ", ".join(f"[{f.prospect.name}](/prospects/{f.prospect.id})" for f in d.followups[:TOP]) + ".")
    if d.replies:
        lines.append(f"{len(d.replies)} replies waiting: " + ", ".join(f"[{r.prospect.name}](/prospects/{r.prospect.id})" for r in d.replies[:TOP]) + ".")
    if d.new_leads:
        lines.append(f"{len(d.new_leads)} new leads routed to them: " + ", ".join(f"[{n.account.name}](/accounts/{n.account.id})" for n in d.new_leads[:TOP]) + ".")
    if d.first_meetings:
        lines.append(f"{len(d.first_meetings)} held first meetings wait on their call (qualified or not) for the sales plan.")
    if d.deals:
        lines.append("Their deals that need a move: " + "; ".join(
            f"[{x.name}](/deals/{x.id}) ({x.stage}, {money(x.value)}, {x.days_in_stage}d in stage: {', '.join(r.replace('_', ' ') for r in x.reasons)})"
            for x in d.deals[:TOP]) + ".")  # fmt: skip
    if d.close_dates:
        lines.append(f"{len(d.close_dates)} of their deals have a past or missing close date.")
    return lines


async def _plan(session: AsyncSession, actor: Actor) -> list[str]:
    card = await plan_service.for_person(session, actor.user_id)
    lines = []
    if card.sdr:
        s = card.sdr
        lines.append(f"Sales plan ({s.month_label}): {s.points} of {s.quota} points ({pct(s.attainment)}), {s.pending_meetings} meetings ({s.pending_points} points) waiting on AEs' calls; "
                     f"activity gate {'met' if s.gate_met else 'not met yet'}.")  # fmt: skip
    if card.ae:
        a = card.ae
        coverage = next((m for m in a.pipeline if m.key == "coverage"), None)
        lines.append(f"Sales plan ({a.quarter_label}): {money(a.quarter_booked)} of {money(a.quarter_quota)} first-year ACV ({pct(a.quarter_attainment)}); "
                     f"year {pct(a.year_attainment)} of {money(a.year_quota)}"
                     + (f"; qualified pipeline {coverage.value}x next quarter's quota against a {coverage.target}x target" if coverage and coverage.tracked else "")
                     + ".")  # fmt: skip
    return lines


async def _team(session: AsyncSession, actor: Actor) -> list[str]:
    a = await attainment.report(session)
    lines = [f"Team, {a.quarter_label}: {money(a.closed)} closed of {money(a.quota)} quota ({pct(a.attainment)} attainment); qualified pipeline "
             f"{money(a.pipeline)} against a {money(a.pipeline_goal)} goal ({pct(a.coverage)} coverage)."]  # fmt: skip
    if a.rows:
        lines.append("By AE: " + "; ".join(f"{r.person.name} {pct(r.attainment)} attainment, {pct(r.coverage)} coverage" for r in a.rows) + ".")
    s = await analytics.scope(session, actor, window_days=7, from_date=None, to_date=None, rep_id=[], geography=[])
    moved = await analytics.get_analytics_movement(session, s)
    lines.append("Pipeline this week: " + ", ".join(f"{b.label.lower()} {b.deals} ({money(b.value)})" for b in moved.buckets if b.deals) + "." if any(b.deals for b in moved.buckets) else "No pipeline movement this week.")
    risks = await analytics.get_analytics_risks(session, s)
    if risks.deals:
        lines.append(f"{len(risks.deals)} of {risks.open_deals} open deals are flagged at risk; the biggest: " + "; ".join(
            f"[{d.name}](/deals/{d.id}) ({d.owner.name if d.owner else 'no AE'}, {d.stage_label}, {money(d.value)}: {', '.join(r.label for r in d.reasons)})"
            for d in sorted(risks.deals, key=lambda d: -(d.value or 0))[:5]) + ".")  # fmt: skip
    return lines


async def _inbound(session: AsyncSession, actor: Actor) -> list[str]:
    m = await marketing.get_marketing_summary(session, actor, days=30)
    funnel = ", ".join(f"{step.label.lower()} {step.count}" for step in m.funnel)
    top = sorted(m.channels, key=lambda c: -c.added)[:4]
    return [f"Inbound, last 30 days: {m.prospects_added} added; {funnel}; won {money(m.won_value)}. Waiting on sales: {m.pickup.unassigned} unassigned, "
            f"{m.pickup.waiting} inside the {m.pickup_window_hours}h pickup window, {m.pickup.overdue} overdue."
            + (" Top channels: " + "; ".join(f"{c.label} {c.added} added, {c.demo_done} demos done, {c.closed_won} won" for c in top) + "." if top else "")]  # fmt: skip


async def _section(session: AsyncSession, name: str, build: Callable[[], Awaitable[list[str]]]) -> list[str]:
    try:
        async with session.begin_nested():
            return await build()
    except Exception:  # noqa: BLE001 - a part that fails is left out; Zippy can still look it up with its tools
        logger.exception("Zippy brief: %s failed", name)
        return []


async def build(session: AsyncSession, actor: Actor, tz: str) -> str | None:
    profile = BY_ROLE.get(actor.role, "manager")
    parts: list[str] = []
    if profile in ("sdr", "ae") or profile in TEAM:
        parts += await _section(session, "day", lambda: _day(session, actor, tz))
    if profile in ("sdr", "ae"):
        parts += await _section(session, "plan", lambda: _plan(session, actor))
    if profile in TEAM:
        parts += await _section(session, "team", lambda: _team(session, actor))
    if profile in ("marketing", "marketing_head", "super"):
        parts += await _section(session, "inbound", lambda: _inbound(session, actor))
    if not parts:
        return None
    return "Where they stand right now (from the CRM; use your tools for anything more):\n- " + "\n- ".join(parts)
