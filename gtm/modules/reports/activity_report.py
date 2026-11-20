"""The team activity report, rebuilt: each rep's week of calls, emails, LinkedIn and WhatsApp
touches and prospects booked, against their weekly targets.

- Who is listed: active SDRs and AEs, and anyone on a pod roster; SDRs first, then AEs, then by name.
- Calls, connected and booked come from calls.py, so Aircall calls count (the classic report
  counted only calls a rep logged by hand) and every call counts, whatever stage its deal is at.
- Emails come from mail.py, the classic rule: manual and Instantly sends, and replies. Sends from
  our domains that no user is mapped to are shown as a total instead of being dropped.
- LinkedIn and WhatsApp: touches the rep logged, whatever the outcome.
- The week runs Monday to Sunday in the report's send time zone, as the classic report's does.
"""
from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

from sqlalchemy import String, Text, and_, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import DateTime

from gtm.modules.reports import calls as call_rules
from gtm.modules.reports import mail
from gtm.modules.reports import settings as report_settings
from gtm.modules.reports.calls import Call
from gtm.modules.reports.periods import Period
from gtm.modules.reports.schemas import ActivityGoal, ActivityReport, ActivityRow, ActivityTotals, ReportPeriod
from gtm.modules.accounts import touch_owners
from gtm.platform import ownership
from gtm.platform.identity import UserRecord

REP_ROLES = ("sdr", "ae")
DEFAULT_ZONE = "Asia/Kolkata"
BLOCK = "team_activity_report"

_workspace = table("workspace_settings", column("id"), column("sync_schedule_settings", JSONB))
_activities = table(
    "activities", column("id", UUID), column("type", String), column("medium", String), column("created_by_id", UUID), column("created_at", DateTime),
    column("contact_id", UUID), column("deal_id", UUID), column("content", Text), column("call_outcome", String),
)  # fmt: skip


async def zone(session: AsyncSession) -> ZoneInfo:
    raw = await session.scalar(select(_workspace.c.sync_schedule_settings).where(_workspace.c.id == 1))
    block = raw.get(BLOCK) if isinstance(raw, dict) else None
    name = block.get("send_timezone") if isinstance(block, dict) else None
    try:
        return ZoneInfo(str(name or DEFAULT_ZONE))
    except (KeyError, ValueError):
        return ZoneInfo(DEFAULT_ZONE)


def default_week(today: date) -> tuple[date, date]:
    """The last full Monday-to-Sunday week before ``today``."""
    monday = today - timedelta(days=today.weekday() + 7)
    return monday, monday + timedelta(days=6)


def bounds(start: date, end: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """[start 00:00, the day after end 00:00) in ``tz``, as naive UTC."""
    def midnight(day: date) -> datetime:
        return datetime.combine(day, time(0), tzinfo=tz).astimezone(UTC).replace(tzinfo=None)
    return midnight(start), midnight(end + timedelta(days=1))


async def people(session: AsyncSession) -> list[UserRecord]:
    rostered = set()
    for pod in ("us", "india"):
        _, members = await report_settings.roster(session, pod)
        rostered |= {m.user_id for m in members if m.user_id}
    listed = or_(UserRecord.role.in_(REP_ROLES), UserRecord.id.in_(rostered)) if rostered else UserRecord.role.in_(REP_ROLES)
    users = (await session.scalars(select(UserRecord).where(UserRecord.is_active.is_(True), listed))).all()
    order = {role: i for i, role in enumerate(REP_ROLES)}
    return sorted(users, key=lambda u: (order.get(u.role, len(order)), (u.name or u.email or "").lower()))


# What a rep logs or marks sent by hand, whatever the outcome: LinkedIn, WhatsApp, and the iMessage and video pitch steps (14 Nov 2026).
HAND_LOGGED = ("linkedin", "whatsapp", "imessage", "video_pitch")


class TouchRow(NamedTuple):
    id: uuid.UUID
    channel: str
    created_at: datetime
    contact_id: uuid.UUID | None
    deal_id: uuid.UUID | None
    content: str | None
    call_outcome: str | None
    why: str
    account_owner: str


def social_filter(start: datetime, end: datetime, channels: tuple[str, ...] = ("linkedin", "whatsapp"), outreach_only: bool = True):
    """(channel, where) for the LinkedIn and WhatsApp touches a rep logged in [start, end): the one rule ``touches`` counts and ``touch_rows`` lists."""
    from gtm.modules.accounts import lifecycle  # here: lifecycle imports modules that import this one

    a = _activities
    channel = func.coalesce(func.nullif(func.lower(a.c.medium), ""), func.lower(a.c.type))
    return channel, and_(channel.in_(channels), a.c.created_by_id.is_not(None), a.c.created_at >= start, a.c.created_at < end, *([lifecycle.not_outreach_off(a.c.contact_id, a.c.deal_id, a.c.created_at)] if outreach_only else []))


async def touches(session: AsyncSession, start: datetime, end: datetime, channels: tuple[str, ...] = ("linkedin", "whatsapp"), owners: ownership.TouchOwners | None = None, outreach_only: bool = True) -> Counter[tuple[uuid.UUID | None, str]]:
    """What reps logged, counted for an owner of the touch's account as it is now (key None: Unassigned); a touch on someone else's account counts for nobody."""
    a = _activities
    channel, where = social_filter(start, end, channels, outreach_only)
    owners = owners or await touch_owners.touch_owners(session)
    counted: Counter[tuple[uuid.UUID | None, str]] = Counter()
    for rep, kind, contact_id, deal_id in (await session.execute(select(a.c.created_by_id, channel, a.c.contact_id, a.c.deal_id).where(where))).all():
        credit = owners.credit(rep, contact_id, deal_id)
        if credit.counts:
            counted[(credit.rep, kind)] += 1
    return counted


async def touch_rows(session: AsyncSession, start: datetime, end: datetime, rep: uuid.UUID | None, channels: tuple[str, ...] = ("linkedin", "whatsapp"), owners: ownership.TouchOwners | None = None, outreach_only: bool = True) -> list:
    """The touches ``touches`` counts for one rep (None: Unassigned), newest first: (id, channel, created_at, contact_id, deal_id, content, call_outcome, why, account_owner)."""
    a = _activities
    channel, where = social_filter(start, end, channels, outreach_only)
    owners = owners or await touch_owners.touch_owners(session)
    out = []
    for row in (await session.execute(
        select(a.c.id, channel.label("channel"), a.c.created_at, a.c.contact_id, a.c.deal_id, a.c.content, a.c.call_outcome, a.c.created_by_id)
        .where(where).order_by(a.c.created_at.desc())
    )).all():  # fmt: skip
        credit = owners.credit(row.created_by_id, row.contact_id, row.deal_id)
        if credit.counts and credit.rep == rep:
            out.append(TouchRow(*row[:7], credit.why, credit.account_owner))
    return out


def first_bookings(calls: list[Call]) -> dict[str, Call]:
    """A prospect booked twice counts once, for the first rep who booked them."""
    first: dict[str, Call] = {}
    for call in sorted((c for c in calls if c.booked and c.rep_id), key=lambda c: c.at):
        first.setdefault(str(call.contact_id) if call.contact_id else call.key, call)
    return first


def _goal(targets: report_settings.Targets, user: UserRecord, metric: str, value: int, weekdays: int) -> ActivityGoal | None:
    weekly = targets.weekly_target(user.id, user.role, metric)
    if not weekly or not weekdays:
        return None
    target = round(weekly * weekdays / 5, 1)
    return ActivityGoal(target=target, rag=targets.rag(value, target))


async def build(session: AsyncSession, start: date, end: date, tz: ZoneInfo) -> ActivityReport:
    lo, hi = bounds(start, end, tz)
    period = Period("custom", start, end)
    users = await people(session)
    calls = await call_rules.load(session, lo, hi)
    by_rep: dict[uuid.UUID, list[Call]] = defaultdict(list)
    for call in calls:
        if call.rep_id:
            by_rep[call.rep_id].append(call)
    booked = Counter(c.rep_id for c in first_bookings(calls).values())
    emails = await mail.counts(session, lo, hi)
    logged = await touches(session, lo, hi, HAND_LOGGED)
    targets = await report_settings.targets(session)

    rows = []
    for user in users:
        mine = by_rep.get(user.id, [])
        connected = sum(c.connected for c in mine)
        sent = emails.get(user.id) or mail.EmailCounts()
        linkedin, whatsapp, imessage, video_pitch = (logged[(user.id, kind)] for kind in HAND_LOGGED)
        quiet = bool(period.weekdays) and not (mine or sent.sent or linkedin or whatsapp or imessage or video_pitch)
        rows.append(ActivityRow(
            user_id=user.id, name=user.name or user.email, role=user.role, calls=len(mine), connected=connected,
            connect_rate=connected / len(mine) if mine else None, booked=booked[user.id], emails_sent=sent.sent,
            manual_emails=sent.manual, instantly_emails=sent.instantly, replies=sent.replied, linkedin=linkedin, whatsapp=whatsapp, imessage=imessage, video_pitch=video_pitch,
            connected_goal=_goal(targets, user, "calls_connected", connected, period.weekdays),
            emails_goal=_goal(targets, user, "emails_sent", sent.sent, period.weekdays),
            booked_goal=_goal(targets, user, "demos_booked", booked[user.id], period.weekdays),
            flags=["No calls, emails or touches logged."] if quiet else [],
        ))  # fmt: skip

    def total(field: str) -> int:
        return sum(getattr(r, field) for r in rows)

    calls_total, connected_total = total("calls"), total("connected")
    totals = ActivityTotals(
        calls=calls_total, connected=connected_total, connect_rate=connected_total / calls_total if calls_total else None,
        booked=total("booked"), emails_sent=total("emails_sent"), manual_emails=total("manual_emails"),
        instantly_emails=total("instantly_emails"), replies=total("replies"), linkedin=total("linkedin"), whatsapp=total("whatsapp"), imessage=total("imessage"), video_pitch=total("video_pitch"),
        unattributed_emails=(emails.get(None) or mail.EmailCounts()).sent,
    )  # fmt: skip
    return ActivityReport(
        period=ReportPeriod(type="weekly" if (end - start).days == 6 and start.weekday() == 0 else "custom", start=start, end=end, label=period.label),
        timezone=tz.key, rows=rows, totals=totals,
    )  # fmt: skip
