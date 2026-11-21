"""First meetings that came from outreach (S-1.9, Rakesh 21 Nov): two columns, "Meetings booked" and "Meetings in period", by one rule.

A meeting counts when it is external, not cancelled, not hidden, with someone from the account in it (the page's own filters, ``meeting_counts``), AND
(2) no open deal existed at its account before it was booked (a deal made on or after the booking does not disqualify it), AND (3) an outbound step (email, call dial,
LinkedIn connect or message) reached someone at the account in the 60 days before the booking. LOOSE: a response before the booking is not required.
Deal meetings are not counted and not shown. Credit: the AE who owns the account (the deal's AE of the meeting, else the account's AE), and for the SDR the rep
whose latest outbound step at the account led to it, else the account's SDR. Booked on = when the meeting was created, or its own date if it was created after it
(a tl;dv row is imported after the meeting). ``meeting_counts.counts`` and ``milestones.count`` stay as they are for the Funnel view; Partnerships does not read this.
"""
from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.facts import DealFact
from gtm.modules.analytics.journey_tables import accounts, meetings as m, people, touches
from gtm.modules.analytics.meeting_counts import SOURCES, _dedupe
from gtm.modules.analytics.vocabulary import Stages
from gtm.modules.analytics.window import Window
from gtm.modules.mailboxes import privacy
from gtm.modules.reports import mail
from gtm.modules.meetings.work import hidden_ids
from gtm.platform import workspace
from gtm.platform.ownership import credited_ae

TOUCH_WITHIN = dt.timedelta(days=60)
OUTBOUND = {"call": "Call", "email": "Email", "linkedin_connect": "LinkedIn connect", "linkedin_message": "LinkedIn message"}
HELD, NO_SHOW, RESCHEDULED = "completed", "no_show", "rescheduled"
# Meetings booked a week each person is held to (Rakesh, 21 Nov): the Goal % is meetings booked over this times the weeks in the period.
GOAL_PER_WEEK = {"ae": 4.0, "sdr": 3.0}


@dataclass(frozen=True)
class Found:
    meeting_id: uuid.UUID
    company_id: uuid.UUID | None
    deal_id: uuid.UUID | None
    booked_at: dt.datetime
    at: dt.datetime  # the meeting's own date
    type: str | None
    status: str | None
    title: str | None
    ae: uuid.UUID | None
    sdr: uuid.UUID | None
    touch_at: dt.datetime
    touch: str  # the channel of the outbound step that led to it
    touch_by: uuid.UUID | None


async def _trail(session: AsyncSession, company_ids: set[uuid.UUID], start: dt.datetime, end: dt.datetime) -> dict[uuid.UUID, list[tuple[dt.datetime, str, uuid.UUID | None]]]:
    """Our outbound steps (email sent, call, LinkedIn connect or message) at just these accounts, read by their people only: a handful of accounts, never a pass over everyone's work, so a meeting made long before it was held costs nothing extra."""
    if not company_ids:
        return {}
    people_at = dict((await session.execute(select(people.c.id, people.c.company_id).where(people.c.company_id.in_(company_ids)))).all())
    if not people_at:
        return {}
    ids = set(people_at)
    out: dict[uuid.UUID, list[tuple[dt.datetime, str, uuid.UUID | None]]] = {}
    index = await mail.index_of(session)
    for row in await mail.load_rows(session, start, end + dt.timedelta(seconds=1), contact_ids=ids):
        if mail.kind(row) == "send" and mail.is_send(row, index) and row.contact_id in people_at:
            out.setdefault(people_at[row.contact_id], []).append((row.created_at, "email", mail.send_rep(row, index)))
    channel = func.coalesce(func.nullif(func.lower(touches.c.medium), ""), func.lower(touches.c.type))
    event = touches.c.metadata["event"].astext
    for row in (await session.execute(
        select(touches.c.contact_id, touches.c.created_at, touches.c.created_by_id, channel.label("channel"), event.label("event"))
        .where(touches.c.contact_id.in_(ids), touches.c.created_at >= start, touches.c.created_at <= end, channel.in_(("call", "linkedin")))
    )).all():  # fmt: skip
        if row.channel == "call":
            out.setdefault(people_at[row.contact_id], []).append((row.created_at, "call", row.created_by_id))
        elif row.event in ("linkedin_connect", "linkedin_message"):
            out.setdefault(people_at[row.contact_id], []).append((row.created_at, row.event, row.created_by_id))
    return out


async def load(session: AsyncSession, window: Window, facts: list[DealFact], stages: Stages) -> list[Found]:
    """Every outreach-first meeting booked or held in the window, each with who it counts for and the touch behind it."""
    booked_on = func.least(m.c.created_at, m.c.scheduled_at)
    rows = (await session.execute(
        select(m, booked_on.label("booked_at")).where(
            m.c.is_internal.is_(False), or_(m.c.company_id.is_not(None), m.c.deal_id.is_not(None)),
            or_(m.c.status.is_(None), m.c.status != "cancelled"), m.c.id.not_in(hidden_ids()), privacy.meeting_mapped(m), workspace.mine(m.c.workspace),
            or_(m.c.scheduled_at.between(window.start, window.end - dt.timedelta(microseconds=1)), booked_on.between(window.start, window.end - dt.timedelta(microseconds=1))),
        )
    )).all()  # fmt: skip
    kept = _dedupe([row for row in rows if (row.external_source or "").strip().lower() in SOURCES])
    if not kept:
        return []
    fact_company = {fact.id: fact.company_id for fact in facts}
    by_company: dict[uuid.UUID, list[DealFact]] = {}
    for fact in facts:
        if fact.company_id:
            by_company.setdefault(fact.company_id, []).append(fact)
    company_ids = {row.company_id or fact_company.get(row.deal_id) for row in kept} - {None}
    trail = await _trail(session, company_ids, min(row.booked_at for row in kept) - TOUCH_WITHIN, max(row.booked_at for row in kept))
    held = {row.id: row for row in (await session.execute(select(accounts.c.id, accounts.c.assigned_to_id, accounts.c.sdr_id).where(accounts.c.id.in_(company_ids)))).all()} if company_ids else {}
    owner_of = {fact.id: fact.owner_id for fact in facts}
    out = []
    for row in kept:
        company = row.company_id or fact_company.get(row.deal_id)
        if company is None:
            continue
        # (2) a deal that already existed and was still open when the meeting was booked makes it a deal meeting.
        if any(fact.created_at < row.booked_at and not (fact.ended_at is not None and fact.ended_at <= row.booked_at) for fact in by_company.get(company, [])):
            continue
        # (3) an outbound step at the account in the 60 days before the booking (loose: no response needed).
        before = [t for t in trail.get(company, []) if row.booked_at - TOUCH_WITHIN <= t[0] <= row.booked_at]
        if not before:
            continue
        last = max(before, key=lambda t: t[0])
        account = held.get(company)
        out.append(Found(row.id, company, row.deal_id, row.booked_at, row.scheduled_at, row.meeting_type, row.status, row.title,
                         credited_ae(owner_of.get(row.deal_id), account.assigned_to_id if account else None), last[2] or (account.sdr_id if account else None), last[0], last[1], last[2]))  # fmt: skip
    return out


def mine(found: list[Found], window: Window, person: uuid.UUID, role: str) -> list[Found]:
    """The meetings that count for this person: an AE's by the account's AE, an SDR's by the rep whose outreach led to them, anyone else's either."""
    return [f for f in found if (f.ae == person if role == "ae" else f.sdr == person if role == "sdr" else person in (f.ae, f.sdr))]


def team(found: list[Found], window: Window, kind: str = "booked") -> list[Found]:
    """The whole team's meetings: each meeting once, even when it counts for an AE and an SDR (the two credits are one meeting). The team line's number and its list are this."""
    return [f for f in {f.meeting_id: f for f in found}.values() if in_kind(f, window, kind)]


def _booked(f: Found, window: Window) -> bool:
    return f.booked_at in window


def _held(f: Found, window: Window) -> bool:
    return f.at in window


def in_kind(f: Found, window: Window, kind: str) -> bool:
    """Whether one meeting is behind one number: the list a click opens is this filter."""
    return {
        "booked": _booked(f, window), "booked_in_period": _booked(f, window) and _held(f, window), "booked_future": _booked(f, window) and f.at >= window.end,
        "in_period": _held(f, window), "in_period_booked": _held(f, window) and _booked(f, window), "in_period_earlier": _held(f, window) and not _booked(f, window),
        "held": _held(f, window) and f.status == HELD, "no_show": _held(f, window) and f.status == NO_SHOW, "rescheduled": _held(f, window) and f.status == RESCHEDULED,
    }.get(kind, False)  # fmt: skip


def goal(booked: int, window: Window, role: str) -> tuple[float | None, float | None, float | None]:
    """(per week, target for the period, percent) for an AE or an SDR; a period's weeks are its calendar days over seven."""
    per_week = GOAL_PER_WEEK.get(role)
    if per_week is None:
        return None, None, None
    days = max(-(-(window.end - window.start).total_seconds() // 86400), 1)
    target = per_week * days / 7
    return per_week, round(target, 2), round(100 * booked / target, 1)


def counts(found: list[Found], window: Window, person: uuid.UUID, role: str):
    from gtm.modules.analytics.meeting_schemas import OutreachMeetingCounts

    mine_ = mine(found, window, person, role)
    made = {kind: sum(in_kind(f, window, kind) for f in mine_) for kind in OutreachMeetingCounts.model_fields if not kind.startswith("goal")}
    per_week, target, percent = goal(made["booked"], window, role)
    return OutreachMeetingCounts(**made, goal_per_week=per_week, goal_target=target, goal_percent=percent)
