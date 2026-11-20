"""An AE's year on the plan: first-year ACV against a ramp-aware quota, and the activity and pipeline targets behind the gate.

- Booked: won deals the AE owns, at first-year ACV (the deal value unless first-year ACV is set), in USD at the plan's
  rates, counted on the day they were won. Deals the CEO closed himself earn no quota credit.
- Qualified pipeline: open deals in the plan's qualified stages. New qualified pipeline: deals that first reached one
  of those stages in the month.
- Updated within a day: after a held client meeting, its deal's next step or stage changed within the plan's
  follow-up hours, or (with no deal) the meeting's notes were written in that time.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Numeric, String, Text, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.plan.calendar import Span, fiscal_year_of, month_of, months_in, months_of, next_quarter, quarter_of, quarters_of
from gtm.modules.meetings.work import hidden_ids
from gtm.modules.plan.first_meetings import Context, local_day
from gtm.modules.plan import lists
from gtm.modules.plan.quotas import AE_CLOSURE, Quotas
from gtm.modules.plan.schemas import AeCard, AeDeal, FirstMeeting, HeldMeeting, PipelineBucket, PlanSettings
from gtm.modules.plan.sdr import gate, measure
from gtm.platform import workspace

_deals = workspace.table(
    "deals", column("id", UUID), column("name", String), column("company_id", UUID), column("stage", String), column("value", Numeric),
    column("currency_code", String), column("first_year_acv", Numeric), column("founder_role", String), column("close_date", Date),
    column("assigned_to_id", UUID), column("deleted_at", DateTime), column("next_step_updated_at", DateTime),
)  # fmt: skip
_companies = table("companies", column("id", UUID), column("name", String), column("assigned_to_id", UUID))
_history = table("deal_stage_history", column("deal_id", UUID), column("to_stage", String), column("changed_at", DateTime))
_meetings = table(
    "meetings", column("id", UUID), column("scheduled_at", DateTime), column("status", String), column("meeting_type", String),
    column("is_internal", Boolean), column("deal_id", UUID), column("company_id", UUID), column("owner_user_id", UUID),
    column("raw_notes", Text), column("next_steps", Text), column("updated_at", DateTime), column("title", String), column("workspace", String),
)  # fmt: skip


ROI_REVIEW = "roi_review"
BUCKET_LABELS = {"this": "Closing {this}", "next": "Closing {next}", "later": "Closing later", "unscheduled": "No close date", "past": "Close date has passed"}


def usd(settings: PlanSettings, row: Any) -> float:
    amount = row.first_year_acv if row.first_year_acv is not None else row.value
    return float(amount or 0) * settings.fx_to_usd.get((row.currency_code or "USD").upper(), 1.0)


def quarter_quota(settings: PlanSettings, starts_on: date | None, index: int, quarter: Span, quotas: Quotas | None = None, user_id: uuid.UUID | None = None) -> float:
    """The quota for a quarter: the person's own row, the ramp, the role's row for the quarter, then the plan's default list."""
    if quotas and (own := quotas.person(AE_CLOSURE, quarter.start, user_id)) is not None:
        return own
    ramp = settings.ae.ramp
    tenure = months_in(starts_on, quarter.start)
    if tenure is not None and tenure <= ramp.no_quota_months:
        return 0.0
    if tenure is not None and tenure <= ramp.no_quota_months + 3:
        return ramp.ramp_quarter_quota
    if quotas and (role := quotas.role(AE_CLOSURE, quarter.start)) is not None:
        return role
    return settings.ae.quarter_quotas[index]


def ramp_label(settings: PlanSettings, starts_on: date | None, day: date) -> str | None:
    tenure = months_in(starts_on, day)
    ramp = settings.ae.ramp
    if tenure is None or tenure > ramp.no_quota_months + 3:
        return None
    if tenure <= ramp.no_quota_months:
        return f"Month {max(tenure, 1)} of ramp: no quota yet"
    return f"Month {tenure} of ramp: the ramp quarter's quota applies"


async def won_deals(session: AsyncSession, settings: PlanSettings, year: Span) -> dict[uuid.UUID, list[AeDeal]]:
    """Won deals by AE, won within ``year``."""
    d, c, h = _deals, _companies, _history
    first_won = select(h.c.deal_id, func.min(h.c.changed_at).label("at")).where(h.c.to_stage == settings.won_stage).group_by(h.c.deal_id).subquery()
    rows = (await session.execute(
        select(d, c.c.name.label("account_name"), first_won.c.at.label("won_at"))
        .select_from(d.outerjoin(c, c.c.id == d.c.company_id).outerjoin(first_won, first_won.c.deal_id == d.c.id))
        .where(d.c.stage == settings.won_stage, d.c.deleted_at.is_(None), d.c.assigned_to_id.is_not(None))
    )).all()  # fmt: skip
    out: dict[uuid.UUID, list[AeDeal]] = defaultdict(list)
    for r in rows:
        won_on = r.close_date or (r.won_at.date() if r.won_at else None)
        if won_on is None or not year.contains(won_on):
            continue
        out[r.assigned_to_id].append(AeDeal(id=r.id, name=r.name or "Deal", account=r.account_name, acv_usd=round(usd(settings, r), 2),
                                            won_on=won_on, founder_role=r.founder_role))  # fmt: skip
    return out


async def pipeline_rows(session: AsyncSession, settings: PlanSettings, start: datetime, end: datetime) -> tuple[list[tuple[uuid.UUID, uuid.UUID, float, date | None]], list[tuple[uuid.UUID, uuid.UUID, float]]]:
    """(open qualified deals now as (AE, deal, USD, close date), deals that first reached a qualified stage in [start, end) naive UTC as (AE, deal, USD))."""
    d, h = _deals, _history
    open_rows = (await session.execute(select(d).where(d.c.stage.in_(settings.qualified_stages), d.c.deleted_at.is_(None), d.c.assigned_to_id.is_not(None)))).all()
    entered = select(h.c.deal_id, func.min(h.c.changed_at).label("at")).where(h.c.to_stage.in_(settings.qualified_stages)).group_by(h.c.deal_id).subquery()
    new_rows = (await session.execute(
        select(d, entered.c.at).select_from(d.join(entered, entered.c.deal_id == d.c.id))
        .where(d.c.deleted_at.is_(None), d.c.assigned_to_id.is_not(None), entered.c.at >= start, entered.c.at < end)
    )).all()  # fmt: skip
    return [(r.assigned_to_id, r.id, usd(settings, r), r.close_date) for r in open_rows], [(r.assigned_to_id, r.id, usd(settings, r)) for r in new_rows]


async def pipeline(session: AsyncSession, settings: PlanSettings, start: datetime, end: datetime) -> tuple[dict[uuid.UUID, float], dict[uuid.UUID, float]]:
    """(open qualified pipeline now, new qualified pipeline in [start, end) naive UTC) in USD, by AE."""
    open_rows, new_rows = await pipeline_rows(session, settings, start, end)
    open_by: dict[uuid.UUID, float] = defaultdict(float)
    new_by: dict[uuid.UUID, float] = defaultdict(float)
    for ae, _, amount, _ in open_rows:
        open_by[ae] += amount
    for ae, _, amount in new_rows:
        new_by[ae] += amount
    return open_by, new_by


async def open_qualified(session: AsyncSession, settings: PlanSettings) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """The open deals in the plan's qualified stages, by AE, largest first: the deals behind ``pipeline``'s open total."""
    d, c = _deals, _companies
    rows = (await session.execute(
        select(d, c.c.name.label("account_name")).select_from(d.outerjoin(c, c.c.id == d.c.company_id))
        .where(d.c.stage.in_(settings.qualified_stages), d.c.deleted_at.is_(None), d.c.assigned_to_id.is_not(None))
    )).all()  # fmt: skip
    out: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        out[r.assigned_to_id].append({"id": r.id, "name": r.name or "Deal", "account": r.account_name, "stage": r.stage,
                                      "acv_usd": round(usd(settings, r), 2), "close_date": r.close_date})  # fmt: skip
    for deals in out.values():
        deals.sort(key=lambda deal: deal["acv_usd"], reverse=True)
    return out


@dataclass
class Held:
    """An AE's held client meetings in a period: how many, how many had their deal updated in time, how many were ROI reviews."""

    held: int = 0
    updated: int = 0
    roi: int = 0
    meetings: list[HeldMeeting] = field(default_factory=list)
    ids: list[uuid.UUID] = field(default_factory=list)  # every held meeting, not just the ones shown
    roi_ids: list[uuid.UUID] = field(default_factory=list)


async def roi_ever_recorded(session: AsyncSession) -> bool:
    """Whether anyone has ever marked a meeting as an ROI review: until then the target can't be measured."""
    return bool(await session.scalar(select(_meetings.c.id).where(_meetings.c.meeting_type == ROI_REVIEW).limit(1)))


async def follow_ups(session: AsyncSession, settings: PlanSettings, start: datetime, end: datetime) -> dict[uuid.UUID, Held]:
    """By AE: their held client meetings in [start, end) naive UTC, and how those went."""
    m, d, c, h = _meetings, _deals, _companies, _history
    rows = (await session.execute(
        select(m.c.id, m.c.scheduled_at, m.c.meeting_type, m.c.deal_id, m.c.raw_notes, m.c.next_steps, m.c.updated_at, d.c.next_step_updated_at, m.c.title,
               c.c.name.label("account_name"), func.coalesce(d.c.assigned_to_id, c.c.assigned_to_id).label("ae"))
        .select_from(m.outerjoin(d, d.c.id == m.c.deal_id).outerjoin(c, c.c.id == m.c.company_id))
        .where(workspace.mine(m.c.workspace), m.c.status == "completed", func.coalesce(m.c.is_internal, False).is_(False), m.c.id.not_in(hidden_ids()), m.c.scheduled_at >= start, m.c.scheduled_at < end)
        .order_by(m.c.scheduled_at.desc())
    )).all()  # fmt: skip
    window = timedelta(hours=settings.ae.follow_up_hours)
    moves: dict[uuid.UUID, list[datetime]] = defaultdict(list)
    deal_ids = {r.deal_id for r in rows if r.deal_id}
    if deal_ids:
        for deal_id, at in await session.execute(select(h.c.deal_id, h.c.changed_at).where(h.c.deal_id.in_(deal_ids), h.c.changed_at >= start)):
            moves[deal_id].append(at)
    out: dict[uuid.UUID, Held] = defaultdict(Held)
    for r in rows:
        if r.ae is None:
            continue
        stats = out[r.ae]
        stats.held += 1
        stats.roi += r.meeting_type == ROI_REVIEW
        stats.ids.append(r.id)
        if r.meeting_type == ROI_REVIEW:
            stats.roi_ids.append(r.id)
        lo, hi = r.scheduled_at, r.scheduled_at + window
        if r.deal_id:
            done = bool(r.next_step_updated_at and lo <= r.next_step_updated_at <= hi) or any(lo <= at <= hi for at in moves[r.deal_id])
        else:
            done = bool((r.raw_notes or r.next_steps) and r.updated_at and r.updated_at <= hi)
        stats.updated += done
        if len(stats.meetings) < 30:
            stats.meetings.append(HeldMeeting(id=r.id, title=r.title or "Meeting", at=r.scheduled_at, account=r.account_name, roi_review=r.meeting_type == ROI_REVIEW))
    return dict(out)


def card(ctx: Context, user_id: uuid.UUID, starts_on: date | None, day: date, meetings: list[FirstMeeting], won: list[AeDeal],
         buckets: dict[str, list[tuple[uuid.UUID, float]]], new_pipeline: float, held: Held, period: str = "quarter", roi_recorded: bool = True) -> AeCard:  # fmt: skip
    """The AE's quarter (default) or month. Activity targets are monthly numbers, so a quarter holds three months of them."""
    rules = ctx.settings
    year = fiscal_year_of(day, rules.fiscal_year_start_month)
    index, quarter = quarter_of(day, rules.fiscal_year_start_month)
    next_index, upcoming = next_quarter(day, rules.fiscal_year_start_month)
    month = month_of(day)
    span, scale = (quarter, len(months_of(quarter))) if period == "quarter" else (month, 1)
    credited = [w for w in won if w.founder_role != "closed"]
    in_quarter = lists.won_deals(won, quarter)
    quarter_booked = sum(w.acv_usd for w in in_quarter)
    year_booked = sum(w.acv_usd for w in credited)
    q_quota = quarter_quota(rules, starts_on, index, quarter, ctx.quotas, user_id)
    year_quota = sum(quarter_quota(rules, starts_on, i, q, ctx.quotas, user_id) for i, q in enumerate(quarters_of(year)))
    year_attainment = round(100 * year_booked / year_quota, 1) if year_quota else None

    qualified = lists.ae_meetings("qualified", meetings, user_id, span, ctx)
    decided = lists.ae_meetings("marked", meetings, user_id, span, ctx)
    waiting = lists.ae_meetings("waiting", meetings, user_id, span, ctx)
    on_time = sum(1 for f in decided if f.qualification and local_day(f.qualification.decided_at, ctx.tz) <= f.due)
    targets = rules.ae.activity
    activity = [
        measure("qualified_first_meetings", "Qualified first meetings held", len(qualified), targets.qualified_first_meetings * scale),
        measure("self_sourced", "…of them sourced by you (no SDR, not a marketing lead)", len(lists.ae_meetings("self_sourced", meetings, user_id, span, ctx)), targets.self_sourced_meetings * scale),
        measure("marked_on_time", f"Marked qualified or not within {rules.qualify_within_days} business days", round(100 * on_time / len(decided), 1) if decided else 0,
                100 if decided else None, unit="percent", tracked=bool(decided)),
        measure("updated_in_time", f"Deal updated within {rules.ae.follow_up_hours} hours of a meeting", round(100 * held.updated / held.held, 1) if held.held else 0,
                100 if held.held else None, unit="percent", tracked=bool(held.held)),
        measure("roi_reviews", "ROI reviews delivered", held.roi, targets.roi_reviews * scale, tracked=roi_recorded),
    ]  # fmt: skip
    amounts = {key: round(sum(amount for _, amount in buckets.get(key, [])), 2) for key in lists.PIPELINE_BUCKETS}
    open_pipeline = amounts["next"]  # the pipeline for next quarter is what closes next quarter
    next_quota = quarter_quota(rules, starts_on, next_index, upcoming, ctx.quotas, user_id)
    needed = round(next_quota * rules.ae.pipeline.coverage, 2)
    coverage = round(open_pipeline / next_quota, 2) if next_quota else None
    new_target = rules.ae.pipeline.new_qualified_monthly * scale
    pipe = [
        measure("coverage", f"Pipeline closing {upcoming.label} vs its quota", coverage or 0, rules.ae.pipeline.coverage if next_quota else None, unit="ratio",
                tracked=bool(next_quota)),
        measure("new_qualified", f"New qualified pipeline this {period}", round(new_pipeline, 2), new_target, unit="usd"),
        measure("open_qualified", f"Qualified pipeline closing {upcoming.label}", round(open_pipeline, 2), None, unit="usd"),
    ]  # fmt: skip
    pipeline_met = all(m.percent is not None and m.percent >= 100 for m in pipe[:2] if m.tracked)
    gates = rules.ae.gates
    return AeCard(
        period="month" if period == "month" else "quarter", window_start=span.start, window_end=span.end, quarter_label=quarter.label, year_label=year.label, month_label=month.label,
        quarter_booked=round(quarter_booked, 2), quarter_quota=q_quota, quarter_attainment=round(100 * quarter_booked / q_quota, 1) if q_quota else None,
        year_booked=round(year_booked, 2), year_quota=year_quota, year_attainment=year_attainment, gate=max((g for g in gates if (year_attainment or 0) >= g), default=None),
        next_gate=min((g for g in gates if (year_attainment or 0) < g), default=None), activity=activity, pipeline=pipe,
        gate_met=gate(activity, rules.ae.activity_gate, rules.gate_rule) and pipeline_met, ramp=ramp_label(rules, starts_on, day),
        won=sorted(won, key=lambda w: w.won_on or date.min, reverse=True), quarter_won=sorted(in_quarter, key=lambda w: w.won_on or date.min, reverse=True), won_without_amount=len(lists.won_without_amount(won, quarter)),
        next_quarter_label=upcoming.label, next_quarter_quota=next_quota, pipeline_needed=needed, open_pipeline=round(open_pipeline, 2), held=held.meetings,
        still_to_close=max(round(q_quota - quarter_booked, 2), 0.0), pipeline_buckets=[PipelineBucket(key=key, label=BUCKET_LABELS[key].format(this=quarter.label, next=upcoming.label), amount=amounts[key], deals=len(buckets.get(key, []))) for key in lists.PIPELINE_BUCKETS],
        waiting=waiting,
    )  # fmt: skip
