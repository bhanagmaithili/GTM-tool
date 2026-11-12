"""Which first meetings and deals each figure on the Quota tab counts, defined once.

The card's number is the length of the list this module returns, and the Meetings and Deals pages filter by the same list
(``links.py``), so a figure and the page it opens cannot disagree.
"""
from __future__ import annotations

import uuid
from datetime import date

from gtm.modules.plan.calendar import Span
from gtm.modules.plan.first_meetings import Context, in_month
from gtm.modules.plan.schemas import AeDeal, FirstMeeting, PlanSettings

# Meetings: an SDR's points, what waits on the AE, an AE's activity, and the team's queue.
SDR_MEETINGS = ("counted", "pending")
AE_MEETINGS = ("qualified", "self_sourced", "marked", "waiting")
TEAM_MEETINGS = ("waiting_all", "waiting_no_sdr")
HELD_MEETINGS = ("held", "roi_review")
MEETING_KINDS = (*SDR_MEETINGS, *AE_MEETINGS, *TEAM_MEETINGS, *HELD_MEETINGS)
# Qualified pipeline is counted by close date: this quarter, next quarter, later (beyond next quarter), unscheduled (no close date) and
# past (a close date before this quarter, still open: it needs a new date). Unscheduled, later and past count in neither quarter.
PIPELINE_BUCKETS = ("this", "next", "later", "unscheduled", "past")
PIPELINE_KINDS = tuple(f"pipeline_{bucket}" for bucket in PIPELINE_BUCKETS)
DEAL_KINDS = ("won", "won_no_amount", "open_qualified", "new_qualified", *PIPELINE_KINDS)


def _span(meetings: list[FirstMeeting], span: Span, ctx: Context) -> list[FirstMeeting]:
    return [m for m in meetings if in_month(m, span.start, span.end, ctx.tz)]


def sdr_meetings(kind: str, meetings: list[FirstMeeting], user_id: uuid.UUID, span: Span, ctx: Context) -> list[FirstMeeting]:
    """The SDR's first meetings in the span: ``counted`` earn points, ``pending`` still wait on the AE's call."""
    mine = _span([m for m in meetings if m.sdr and m.sdr.id == user_id], span, ctx)
    if kind == "counted":
        return [m for m in mine if m.counted]
    if kind == "pending":
        return [m for m in mine if m.status == "waiting" and not m.inbound]
    return []


def ae_meetings(kind: str, meetings: list[FirstMeeting], user_id: uuid.UUID, span: Span, ctx: Context) -> list[FirstMeeting]:
    """The AE's first meetings: those qualified, sourced by the AE and decided in the span; ``waiting`` is every one still owed a call."""
    mine = [m for m in meetings if m.ae and m.ae.id == user_id]
    if kind == "waiting":
        return [m for m in mine if m.status == "waiting"]
    in_span = _span(mine, span, ctx)
    if kind == "qualified":
        return [m for m in in_span if m.status in ("qualified", "converted")]
    if kind == "self_sourced":
        return [m for m in in_span if m.status in ("qualified", "converted") and m.sdr is None and not m.inbound]
    if kind == "marked":
        return [m for m in in_span if m.qualification is not None]
    return []


def points_of(kind: str, picked: list[FirstMeeting], settings: PlanSettings) -> int | None:
    """What an SDR's list adds up to in points: earned (``counted``) or waiting on the AE (``pending``, at the account's motion). None for other lists."""
    if kind == "counted":
        return sum(m.points or 0 for m in picked)
    if kind == "pending":
        return sum(settings.points_for(m.motion) or 0 for m in picked)
    return None


def team_meetings(kind: str, meetings: list[FirstMeeting]) -> list[FirstMeeting]:
    waiting = [m for m in meetings if m.status == "waiting"]
    if kind == "waiting_all":
        return waiting
    if kind == "waiting_no_sdr":
        return [m for m in waiting if m.sdr is None and not m.inbound]
    return []


def won_deals(won: list[AeDeal], quarter: Span) -> list[AeDeal]:
    """Deals won in the quarter that count toward quota: the CEO's own closes earn no credit."""
    return [w for w in won if w.founder_role != "closed" and w.won_on is not None and quarter.contains(w.won_on)]


def won_without_amount(won: list[AeDeal], quarter: Span) -> list[AeDeal]:
    return [w for w in won_deals(won, quarter) if not w.acv_usd]


def day_in(span: Span, day: date | None) -> bool:
    return day is not None and span.contains(day)


def pipeline_bucket(close: date | None, this: Span, upcoming: Span) -> str:
    """Which quarter an open qualified deal's close date puts it in."""
    if close is None:
        return "unscheduled"
    if close < this.start:
        return "past"
    if close <= this.end:
        return "this"
    return "next" if close <= upcoming.end else "later"


def pipeline_by_bucket(open_rows: list[tuple[uuid.UUID, uuid.UUID, float, date | None]], this: Span, upcoming: Span) -> dict[uuid.UUID, dict[str, list[tuple[uuid.UUID, float]]]]:
    """Each AE's open qualified deals as (deal, USD) per bucket."""
    out: dict[uuid.UUID, dict[str, list[tuple[uuid.UUID, float]]]] = {}
    for owner, deal, amount, close in open_rows:
        out.setdefault(owner, {}).setdefault(pipeline_bucket(close, this, upcoming), []).append((deal, amount))
    return out
