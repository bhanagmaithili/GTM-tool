"""The pod call reports (US and India), rebuilt on the one call-counting rule in calls.py.

For each rep on the pod's roster (Settings → Reports) who calls, over a period of the pod's sales days:
calls, then connected, voicemail, no answer and no outcome (which add up to the calls), prospects
booked on a call (each counted once in the pod, for the first rep who booked them), talk minutes
from finished recordings, prospects called, connected calls against the weekly target, and what
needs attention. Then each booked prospect with the meeting the call set up. Nothing here
writes: the classic preview linked orphaned booked calls to deals as it read them.
"""
from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime

from sqlalchemy import Boolean, Integer, String, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import DateTime

from gtm.modules.meetings.work import hidden_ids
from gtm.modules.reports import calls as call_rules
from gtm.modules.reports import settings as report_settings
from gtm.modules.reports.calls import Call
from gtm.modules.reports.periods import Clock, Period, business_days_before
from gtm.modules.reports.schemas import BookedProspect, PodReport, PodRow, PodTotals, ReportLink, ReportPeriod
from gtm.platform.config import get_settings
from gtm.platform import workspace

# Each pod's block in workspace_settings.sync_schedule_settings, and the classic defaults for its sales day.
POD_BLOCKS = {
    "us": ("sales_report", {"cutoff_tz": "Asia/Kolkata", "cutoff_hour": 6, "label_tz": "America/Chicago"}),
    "india": ("india_sales_report", {"cutoff_tz": "Asia/Kolkata", "cutoff_hour": 0, "label_tz": "Asia/Kolkata"}),
}
BLOCK_POD = {block: pod for pod, (block, _) in POD_BLOCKS.items()}
AVERAGE_DAYS = 5
SKIPPED_MEETINGS = ("cancelled", "rescheduled")
ZONE_WORDS = {"Asia/Kolkata": "India time", "America/Chicago": "Chicago time", "America/New_York": "New York time", "UTC": "UTC"}

_workspace = table("workspace_settings", column("id"), column("sync_schedule_settings", JSONB))
_recordings = table(
    "call_recordings", column("created_by_id", UUID), column("status", String), column("audio_duration_seconds", Integer),
    column("created_at", DateTime), column("deleted_at", DateTime),
)  # fmt: skip
_contacts = table("contacts", column("id", UUID), column("first_name", String), column("last_name", String), column("title", String), column("company_id", UUID))
_companies = table("companies", column("id", UUID), column("name", String), column("events", ARRAY(String)))
_deals = workspace.table("deals", column("id", UUID), column("name", String), column("company_id", UUID), column("is_marketing_lead", Boolean), column("deleted_at", DateTime))
_meetings = table(
    "meetings", column("id", UUID), column("title", String), column("deal_id", UUID), column("company_id", UUID),
    column("scheduled_at", DateTime), column("status", String), column("is_internal", Boolean),
)  # fmt: skip


def zone_words(zone: str) -> str:
    return ZONE_WORDS.get(zone, zone)


async def clock(session: AsyncSession, pod: str) -> Clock:
    block_key, defaults = POD_BLOCKS[pod]
    raw = await session.scalar(select(_workspace.c.sync_schedule_settings).where(_workspace.c.id == 1))
    block = raw.get(block_key) if isinstance(raw, dict) else None
    return Clock.from_settings(block if isinstance(block, dict) else None, **defaults)


def describe(pod_clock: Clock) -> str:
    return f"A sales day ends at {pod_clock.cutoff:%H:%M} {zone_words(pod_clock.cutoff_tz.key)} and is named by its date in {zone_words(pod_clock.label_tz.key)}."


def url(kind: str, record_id: uuid.UUID) -> str:
    return f"{get_settings().frontend_url.rstrip('/')}/{kind}/{record_id}"


def _flags(member: report_settings.Member, calls: int, unknown: int, average: float | None, period: Period) -> list[str]:
    if member.user_id is None:
        return [f"{member.email} isn't an active user, so none of their calls can be counted."]
    flags = []
    if calls == 0 and period.weekdays:
        flags.append("No calls logged.")
    elif average and calls < average / 2:
        flags.append(f"Below half their usual day ({average:g} calls a day over the five weekdays before).")
    if unknown > max(2, calls // 2):
        flags.append(f"{unknown} of {calls} calls have no outcome.")
    return flags


async def _talk_seconds(session: AsyncSession, rep_ids: set[uuid.UUID], start: datetime, end: datetime) -> dict[uuid.UUID, int]:
    if not rep_ids:
        return {}
    r = _recordings
    rows = (await session.execute(
        select(r.c.created_by_id, func.coalesce(func.sum(r.c.audio_duration_seconds), 0))
        .where(r.c.created_by_id.in_(rep_ids), r.c.status == "ready", r.c.deleted_at.is_(None), r.c.created_at >= start, r.c.created_at < end)
        .group_by(r.c.created_by_id)
    )).all()  # fmt: skip
    return {rep: int(seconds) for rep, seconds in rows}


def _meeting_label(at: datetime, pod_clock: Clock) -> str:
    local = at.replace(tzinfo=UTC).astimezone(pod_clock.label_tz)
    return f"{local:%a} {local.day} {local:%b}, {local.hour % 12 or 12}:{local:%M %p %Z}"


async def booked_list(session: AsyncSession, bookings: list[Call], names: dict[uuid.UUID, str], pod_clock: Clock) -> list[BookedProspect]:
    """Each booked prospect, with its account, deal and the first meeting set up after the call."""
    if not bookings:
        return []
    contact_ids = {c.contact_id for c in bookings if c.contact_id}
    contacts = {row.id: row for row in (await session.execute(select(_contacts).where(_contacts.c.id.in_(contact_ids)))).all()} if contact_ids else {}
    deal_ids = {c.deal_id for c in bookings if c.deal_id}
    company_ids = {row.company_id for row in contacts.values() if row.company_id}
    m = _meetings
    meetings = (await session.execute(
        select(m).where(m.c.scheduled_at >= min(c.at for c in bookings), m.c.status.notin_(SKIPPED_MEETINGS), m.c.is_internal.is_not(True), m.c.id.not_in(hidden_ids()),
                        or_(m.c.deal_id.in_(deal_ids), m.c.company_id.in_(company_ids)))
        .order_by(m.c.scheduled_at)
    )).all() if deal_ids or company_ids else []  # fmt: skip
    deal_ids |= {row.deal_id for row in meetings if row.deal_id}
    deals = {row.id: row for row in (await session.execute(select(_deals).where(_deals.c.id.in_(deal_ids), _deals.c.deleted_at.is_(None)))).all()} if deal_ids else {}
    company_ids |= {row.company_id for row in deals.values() if row.company_id}
    companies = {row.id: row for row in (await session.execute(select(_companies).where(_companies.c.id.in_(company_ids)))).all()} if company_ids else {}
    out = []
    for call in sorted(bookings, key=lambda c: c.at):
        contact = contacts.get(call.contact_id) if call.contact_id else None
        company_id = contact.company_id if contact else None
        after = [row for row in meetings if row.scheduled_at >= call.at]
        meeting = next((row for row in after if call.deal_id and row.deal_id == call.deal_id), None) or next(
            (row for row in after if company_id and row.company_id == company_id), None)  # fmt: skip
        deal = deals.get(call.deal_id or (meeting.deal_id if meeting else None))
        company = companies.get(company_id or (deal.company_id if deal else None))
        name = " ".join(p for p in ((contact.first_name or "").strip(), (contact.last_name or "").strip()) if p) if contact else ""
        out.append(BookedProspect(
            rep=names.get(call.rep_id, "") if call.rep_id else "",
            prospect=ReportLink(id=contact.id, name=name or "Unnamed prospect", url=url("prospects", contact.id)) if contact else None,
            title=(contact.title or None) if contact else None,
            account=ReportLink(id=company.id, name=company.name or "Unnamed account", url=url("accounts", company.id)) if company else None,
            deal=ReportLink(id=deal.id, name=deal.name or "Unnamed deal", url=url("deals", deal.id)) if deal else None,
            booked_at=call.at,
            meeting=ReportLink(id=meeting.id, name=meeting.title or "Meeting", url=url("meetings", meeting.id)) if meeting else None,
            meeting_at=meeting.scheduled_at if meeting else None,
            meeting_label=_meeting_label(meeting.scheduled_at, pod_clock) if meeting else "Not on the calendar yet",
            mql=bool(deal and deal.is_marketing_lead),
            events=[e for e in (company.events or []) if e] if company else [],
        ))  # fmt: skip
    return out


async def build(session: AsyncSession, pod: str, period: Period) -> PodReport:
    label, roster = await report_settings.roster(session, pod)
    members = [m for m in roster if m.on_call_report]  # an AE on the pod who doesn't call stays on the roster, not in these rows
    pod_clock = await clock(session, pod)
    targets = await report_settings.targets(session)
    trailing = set(business_days_before(period.start, AVERAGE_DAYS)) if period.single_day else set()
    period_start, _ = pod_clock.window(period.start)
    load_start, _ = pod_clock.window(min(trailing)) if trailing else (period_start, None)
    _, period_end = pod_clock.window(period.end)
    rep_ids = {m.user_id for m in members if m.user_id}

    in_period: dict[uuid.UUID, list[Call]] = defaultdict(list)
    before: Counter[uuid.UUID] = Counter()
    for call in await call_rules.load(session, load_start, period_end):
        if call.rep_id not in rep_ids:
            continue
        day = pod_clock.day_of(call.at)
        if period.start <= day <= period.end:
            in_period[call.rep_id].append(call)
        elif day in trailing:
            before[call.rep_id] += 1

    # A prospect booked twice in the period counts once, for the first rep who booked them.
    first: dict[str, Call] = {}
    for call in sorted((c for group in in_period.values() for c in group if c.booked), key=lambda c: c.at):
        first.setdefault(str(call.contact_id) if call.contact_id else call.key, call)
    booked = Counter(c.rep_id for c in first.values())
    talk = await _talk_seconds(session, rep_ids, period_start, period_end)

    rows = []
    for member in members:
        mine = in_period.get(member.user_id, []) if member.user_id else []
        outcomes = Counter(c.outcome for c in mine)
        connected = outcomes["connected"]
        weekly = targets.weekly_target(member.user_id, member.role, "calls_connected") if member.user_id else None
        target = round(weekly * period.weekdays / 5, 1) if weekly and period.weekdays else None
        average = round(before[member.user_id] / AVERAGE_DAYS, 1) if trailing and member.user_id else None
        rows.append(PodRow(
            user_id=member.user_id, name=member.name, email=member.email, calls=len(mine), connected=connected,
            voicemail=outcomes["voicemail"], no_answer=outcomes["no_answer"], unknown=outcomes["unknown"],
            connect_rate=connected / len(mine) if mine else None, booked=booked[member.user_id] if member.user_id else 0,
            talk_minutes=round(talk.get(member.user_id, 0) / 60, 1) if member.user_id else 0.0,
            prospects=len({c.contact_id for c in mine if c.contact_id}), target=target, rag=targets.rag(connected, target),
            average=average, flags=_flags(member, len(mine), outcomes["unknown"], average, period),
        ))  # fmt: skip

    calls_total = sum(r.calls for r in rows)
    connected_total = sum(r.connected for r in rows)
    with_target = [r for r in rows if r.target is not None]
    team_target = round(sum(r.target for r in with_target), 1) if with_target else None
    totals = PodTotals(
        calls=calls_total, connected=connected_total, voicemail=sum(r.voicemail for r in rows), no_answer=sum(r.no_answer for r in rows),
        unknown=sum(r.unknown for r in rows), connect_rate=connected_total / calls_total if calls_total else None,
        booked=sum(r.booked for r in rows), talk_minutes=round(sum(r.talk_minutes for r in rows), 1),
        prospects=len({c.contact_id for group in in_period.values() for c in group if c.contact_id}), target=team_target,
        rag=targets.rag(sum(r.connected for r in with_target), team_target),
    )  # fmt: skip
    names = {m.user_id: m.name for m in members if m.user_id}
    return PodReport(
        pod=pod, label=label, period=ReportPeriod(type=period.type, start=period.start, end=period.end, label=period.label),
        timezone=describe(pod_clock), rows=rows, totals=totals, booked=await booked_list(session, list(first.values()), names, pod_clock),
    )  # fmt: skip
