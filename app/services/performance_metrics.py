"""
Core Metric Dictionary — the single source of truth for every performance
number shown on any dashboard.

Rules:
- Every metric is an `async` function that takes (session, rep_id?, period).
- Every metric reads raw data; no metric calls another metric (to keep
  traces obvious and make caching simple in Phase 5).
- Outcomes read from `deal_stage_history`. Activities read from `activities`.
  Deduplication exactly as the spec requires.
- `rep_id=None` means workspace-wide (admin view, leaderboards, funnel).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import String, and_, cast, distinct, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.activity import Activity
from app.models.contact import Contact
from app.models.deal import Deal
from app.models.deal_stage_history import DealStageHistory
from app.models.meeting import Meeting
from app.models.user import User
from app.models.user_alias import UserAlias
from app.services.business_days import business_days_between
from app.services.touch_credit import NOT_COUNTED, credited, owners_of
from app.services.metric_definitions import (
    EmailSendCounter,
    build_sender_index,
    call_activity_filter,
    call_unit as _call_unit,
    connected_call_filter,
    dedupe_meetings_across_sources,
    email_activity_filter,
    email_event_kind,
    email_reply_rep_id,
    email_row_columns,
    real_deal,
    email_send_rep_id,
    is_outbound_send,
    linkedin_touch_filter,
    meeting_happened,
    credited_ae_by_meeting,
    meeting_rep_ids,
)


# ── Period resolver ──────────────────────────────────────────────────────────

PeriodGranularity = Literal["week", "month", "quarter", "custom"]


@dataclass(frozen=True)
class Period:
    start: datetime  # inclusive, UTC
    end: datetime    # exclusive, UTC
    granularity: PeriodGranularity
    label: str


def resolve_period(
    granularity: PeriodGranularity,
    anchor: Optional[date] = None,
    tz_offset_hours: int = 0,
    custom_start: Optional[date] = None,
    custom_end: Optional[date] = None,
    tz_name: Optional[str] = None,
) -> Period:
    """
    Turn a granularity + anchor date into an explicit [start, end) window in
    UTC.

    ``tz_name`` (IANA, e.g. "Asia/Kolkata" — normally the workspace_timezone
    analytics setting) makes boundaries fall on LOCAL midnights, DST-correct
    per boundary. It wins over ``tz_offset_hours``, which is kept for callers
    that still pass a plain offset. The anchor "what week/month is it right
    now" question is also answered in that zone — at 2am IST on the 1st, UTC
    is still last month, and the scorecard used to show the wrong period.
    """
    zone: Optional[ZoneInfo] = None
    if tz_name:
        try:
            zone = ZoneInfo(tz_name)
        except Exception:
            zone = None
    if anchor is None:
        anchor = (
            datetime.now(dt_timezone.utc).astimezone(zone).date()
            if zone
            else datetime.utcnow().date()
        )

    if granularity == "custom":
        if not (custom_start and custom_end):
            raise ValueError("custom period requires custom_start and custom_end")
        start_local = datetime.combine(custom_start, time.min)
        end_local = datetime.combine(custom_end + timedelta(days=1), time.min)
        label = f"{custom_start.isoformat()} → {custom_end.isoformat()}"
    elif granularity == "week":
        # ISO week: Monday start, Sunday end.
        monday = anchor - timedelta(days=anchor.weekday())
        start_local = datetime.combine(monday, time.min)
        end_local = start_local + timedelta(days=7)
        iso_year, iso_week, _ = monday.isocalendar()
        label = f"{iso_year}-W{iso_week:02d}"
    elif granularity == "month":
        first = anchor.replace(day=1)
        if first.month == 12:
            next_first = first.replace(year=first.year + 1, month=1)
        else:
            next_first = first.replace(month=first.month + 1)
        start_local = datetime.combine(first, time.min)
        end_local = datetime.combine(next_first, time.min)
        label = first.strftime("%B %Y")
    elif granularity == "quarter":
        q_start_month = ((anchor.month - 1) // 3) * 3 + 1
        first = date(anchor.year, q_start_month, 1)
        if q_start_month + 3 > 12:
            next_first = date(first.year + 1, 1, 1)
        else:
            next_first = date(first.year, q_start_month + 3, 1)
        start_local = datetime.combine(first, time.min)
        end_local = datetime.combine(next_first, time.min)
        label = f"Q{(q_start_month - 1)//3 + 1} {first.year}"
    else:
        raise ValueError(f"unknown granularity: {granularity}")

    if zone is not None:
        start_utc = start_local.replace(tzinfo=zone).astimezone(dt_timezone.utc).replace(tzinfo=None)
        end_utc = end_local.replace(tzinfo=zone).astimezone(dt_timezone.utc).replace(tzinfo=None)
        return Period(start=start_utc, end=end_utc, granularity=granularity, label=label)

    offset = timedelta(hours=tz_offset_hours)
    return Period(
        start=start_local - offset,
        end=end_local - offset,
        granularity=granularity,
        label=label,
    )


def previous_period(period: Period) -> Period:
    """Return the immediately preceding period of the same granularity."""
    span = period.end - period.start
    return Period(
        start=period.start - span,
        end=period.start,
        granularity=period.granularity,
        label=f"prev-{period.label}",
    )


# ── Helpers ──────────────────────────────────────────────────────────────────


def _activity_rep_filter(rep_id: Optional[UUID]):
    if rep_id is None:
        return Activity.id == Activity.id  # always true
    return Activity.created_by_id == rep_id


def _deal_rep_filter(rep_id: Optional[UUID]):
    if rep_id is None:
        return Deal.id == Deal.id
    return Deal.assigned_to_id == rep_id


def _distinct_call_day_key():
    """Group key for call metrics: one rep dialling one contact on one day.

    Repeat dials to the SAME contact on the same day collapse into one unit —
    that is the intended definition, so a rep can't inflate the metric by
    redialling one number.

    Calls with no contact linked (``contact_id IS NULL`` — Aircall couldn't
    match the number to a CRM contact, or the rep logged a manual dial) fall
    back to the activity's own id, so each counts on its own. Coalescing them
    to a constant instead made every unlinked call a rep made in a day collapse
    into a single unit, which silently under-reported dial counts.
    """
    return func.concat(
        func.coalesce(cast(Activity.created_by_id, String), ""),
        ":",
        func.coalesce(
            cast(Activity.contact_id, String),
            cast(Activity.id, String),
        ),
        ":",
        cast(func.date(Activity.created_at), String),
    )


# The shared definition (metric_definitions); the old name stays for callers.
_connected_call_filter = connected_call_filter


# ── Activity metrics ─────────────────────────────────────────────────────────


@dataclass
class ActivityUnits:
    """One rep's dials and touches in a period, counted in the units the scorecard uses."""

    calls: set = field(default_factory=set)
    connected: set = field(default_factory=set)
    dialed: set = field(default_factory=set)
    linkedin: set = field(default_factory=set)
    linkedin_whatsapp: set = field(default_factory=set)


async def _activity_units(session: AsyncSession, period: Period) -> dict[Optional[UUID], ActivityUnits]:
    """Calls, connected calls, contacts dialled and LinkedIn/WhatsApp touches per rep, credited by the current-owner rule.

    A touch counts for a rep only on an account they currently own (app.services.touch_credit); one on nobody's account is
    key None (Unassigned); one on somebody else's counts for nobody. Read once per period per session.
    """
    cache = session.info.setdefault("activity_units", {})
    cache_key = (period.start, period.end)
    if cache_key in cache:
        return cache[cache_key]
    rows = (
        await session.execute(
            select(
                Activity.id, Activity.created_by_id, Activity.contact_id, Activity.deal_id, Activity.created_at,
                _call_unit().label("unit"),
                call_activity_filter().label("is_call"),
                connected_call_filter().label("connected"),
                (Activity.type == "call").label("is_dial"),
                linkedin_touch_filter().label("is_linkedin"),
                linkedin_touch_filter(include_whatsapp=True).label("is_liw"),
            ).where(
                or_(call_activity_filter(), linkedin_touch_filter(include_whatsapp=True)),
                Activity.created_at >= period.start,
                Activity.created_at < period.end,
            )
        )
    ).all()
    owners = await owners_of(session)
    out: dict[Optional[UUID], ActivityUnits] = defaultdict(ActivityUnits)
    for row in rows:
        rep = credited(owners, row.created_by_id, row.contact_id, row.deal_id)
        if rep == NOT_COUNTED:
            continue
        units = out[rep]
        if row.is_call:
            units.calls.add(row.unit)
            if row.connected:
                units.connected.add(row.unit)
        if row.is_dial:
            units.dialed.add((row.created_by_id, row.contact_id or row.id, row.created_at.date()))
        if row.is_linkedin:
            units.linkedin.add(row.id)
        if row.is_liw:
            units.linkedin_whatsapp.add(row.id)
    cache[cache_key] = dict(out)
    return cache[cache_key]


async def _unit_count(session: AsyncSession, rep_id: Optional[UUID], period: Period, field_name: str) -> int:
    """``rep_id`` None is the whole team: every counted unit once, Unassigned included."""
    by_rep = await _activity_units(session, period)
    if rep_id is None:
        return len(set().union(*(getattr(units, field_name) for units in by_rep.values()))) if by_rep else 0
    return len(getattr(by_rep.get(rep_id), field_name, ()) or ())


async def calls_made(
    session: AsyncSession, rep_id: Optional[UUID], period: Period
) -> int:
    """Every dial counted for the rep in the period — one phone call, one unit.

    Counted on accounts the rep currently owns (see ``_activity_units``). This used to count DISTINCT rep+contact+day
    groups; reps count dials, so the deduplicated view stays available as ``contacts_dialed``.
    """
    return await _unit_count(session, rep_id, period, "calls")


async def calls_connected(
    session: AsyncSession, rep_id: Optional[UUID], period: Period
) -> int:
    """Connected dials, in the same one-call units as ``calls_made``.

    Must stay in the same units as ``calls_made`` — ``connect_rate`` divides one by the other. "Connected" is the shared
    definition (metric_definitions.connected_call_filter).
    """
    return await _unit_count(session, rep_id, period, "connected")


async def contacts_dialed(
    session: AsyncSession, rep_id: Optional[UUID], period: Period
) -> int:
    """Distinct rep+contact+day dial groups — the anti-gaming view of ``calls_made`` (redials to one number don't inflate it)."""
    return await _unit_count(session, rep_id, period, "dialed")


@dataclass
class RepEmailCounts:
    sent: int = 0
    manual: int = 0
    instantly: int = 0
    replied: int = 0


async def email_counts_by_rep(session: AsyncSession, period: Period) -> dict[Optional[UUID], RepEmailCounts]:
    """Sends (split manual/Instantly) and replies per rep for the period.

    Every number uses the definitions SalesAnalytics uses (metric_definitions):
    a send belongs to the rep whose mailbox SENT it, resolved through users +
    user_aliases — never created_by_id, which Instantly rows do not carry (so
    every rep's Instantly and Replied counts read 0) and which personal inbox
    sync sets to the syncing rep on mail they RECEIVED or were CC'd on. A
    personal-inbox copy is a send only when the syncing rep sent it, and each
    email_message_id counts once per rep. A reply belongs to the rep it was
    sent to, else the deal's / contact's owner, else its creator.

    A send or reply counts for a rep only on an account they currently own (app.services.touch_credit); one on an account
    nobody owns is key None (Unassigned); one on somebody else's account counts for nobody. Key None also collects sends
    from our domains no user is mapped to, on an account nobody owns. Computed
    once per period per session — the scorecard asks for several of these.
    """
    cache = session.info.setdefault("email_counts_by_rep", {})
    cache_key = (period.start, period.end)
    if cache_key in cache:
        return cache[cache_key]

    rows = (
        await session.execute(
            select(*email_row_columns())
            .where(
                email_activity_filter(),
                Activity.created_at >= period.start,
                Activity.created_at < period.end,
            )
            .order_by(Activity.created_at.asc())
        )
    ).all()
    sender_index = build_sender_index(
        (await session.execute(select(User.id, User.email))).all(),
        (await session.execute(select(UserAlias.user_id, UserAlias.email))).all(),
    )

    replies = [row for row in rows if email_event_kind(row) == "reply"]
    deal_ids = {row.deal_id for row in replies if row.deal_id}
    contact_ids = {row.contact_id for row in replies if row.contact_id}
    deal_owner = dict(
        (await session.execute(select(Deal.id, Deal.assigned_to_id).where(Deal.id.in_(deal_ids)))).all()
    ) if deal_ids else {}
    contact_owner = dict(
        (
            await session.execute(select(Contact.id, Contact.assigned_to_id).where(Contact.id.in_(contact_ids)))
        ).all()
    ) if contact_ids else {}

    counts: dict[Optional[UUID], RepEmailCounts] = defaultdict(RepEmailCounts)
    send_counter = EmailSendCounter()
    owners = await owners_of(session)
    for row in rows:
        kind = email_event_kind(row)
        if kind == "send":
            if not is_outbound_send(row, sender_index):
                continue
            sender = email_send_rep_id(row, sender_index)
            bucket = send_counter.count(row, str(sender))
            # Counted for the rep only on an account they currently own (app.services.touch_credit).
            rep = credited(owners, sender, row.contact_id, row.deal_id)
            if bucket and rep != NOT_COUNTED:
                counts[rep].sent += 1
                setattr(counts[rep], bucket, getattr(counts[rep], bucket) + 1)
        elif kind == "reply":
            rep = credited(
                owners,
                email_reply_rep_id(row, sender_index)
                or deal_owner.get(row.deal_id)
                or contact_owner.get(row.contact_id)
                or row.created_by_id,
                row.contact_id,
                row.deal_id,
            )
            if rep != NOT_COUNTED:
                counts[rep].replied += 1
    cache[cache_key] = dict(counts)
    return cache[cache_key]


def _email_count(counts: dict[Optional[UUID], RepEmailCounts], rep_id: Optional[UUID], field: str) -> int:
    if rep_id is None:
        return sum(getattr(c, field) for c in counts.values())
    return getattr(counts.get(rep_id) or RepEmailCounts(), field)


async def emails_sent(
    session: AsyncSession, rep_id: Optional[UUID], period: Period
) -> int:
    """Outbound emails a rep actually SENT (shared definition, see
    ``email_counts_by_rep``)."""
    return _email_count(await email_counts_by_rep(session, period), rep_id, "sent")


async def emails_sent_manual(
    session: AsyncSession, rep_id: Optional[UUID], period: Period
) -> int:
    """``emails_sent``, narrowed to real sends — Gmail-synced (shared inbox
    or personal) plus manually logged — excluding Instantly automated
    sequence sends. See ``emails_sent_instantly`` for the other half; the two
    always sum to ``emails_sent``."""
    return _email_count(await email_counts_by_rep(session, period), rep_id, "manual")


async def emails_sent_instantly(
    session: AsyncSession, rep_id: Optional[UUID], period: Period
) -> int:
    """``emails_sent``, narrowed to Instantly automated sequence sends only,
    attributed by the rep's Instantly sending mailbox."""
    return _email_count(await email_counts_by_rep(session, period), rep_id, "instantly")


async def emails_replied_to(
    session: AsyncSession, rep_id: Optional[UUID], period: Period, lookback_days: int = 1
) -> int:
    """Prospect replies received in the period (shared definition, see
    ``email_counts_by_rep``)."""
    return _email_count(await email_counts_by_rep(session, period), rep_id, "replied")


async def linkedin_whatsapp_touches(
    session: AsyncSession, rep_id: Optional[UUID], period: Period
) -> int:
    return await _unit_count(session, rep_id, period, "linkedin_whatsapp")


async def linkedin_touches(
    session: AsyncSession, rep_id: Optional[UUID], period: Period
) -> int:
    """LinkedIn only, split out of ``linkedin_whatsapp_touches`` for reports that need the channel on its own. There is no
    LinkedIn API integration in this app — every row here exists only because a rep manually clicked "Log LinkedIn", so this
    counts logging activity, not raw LinkedIn usage. Matches type OR medium: the prospect quick-log writes type="linkedin"
    with no medium. Counted on accounts the rep currently owns."""
    return await _unit_count(session, rep_id, period, "linkedin")


async def rep_activity_counts(
    session: AsyncSession, period: Period, rep_ids: list[UUID]
) -> dict[UUID, dict[str, int]]:
    """The team activity report's numbers for every rep at once, from the one credited pass the per-rep functions above read."""
    by_rep = await _activity_units(session, period)
    return {
        rep_id: {
            "calls_made": len(by_rep[rep_id].calls) if rep_id in by_rep else 0,
            "calls_connected": len(by_rep[rep_id].connected) if rep_id in by_rep else 0,
            "linkedin_touches": len(by_rep[rep_id].linkedin) if rep_id in by_rep else 0,
        }
        for rep_id in rep_ids
    }


async def meetings_done(
    session: AsyncSession, rep_id: Optional[UUID], period: Period
) -> int:
    """Meetings that actually HAPPENED in the period.

    Uses the SHARED definitions (metric_definitions): cross-source dedupe (a
    tl;dv row and its Google Calendar twin count once), happened-inference
    (explicit held status OR past + not cancelled — reps rarely flip the
    status by hand), and owner/deal-owner/attendee attribution. The old
    version required status in (held, completed, done) on raw rows, so it
    undercounted vs the dashboard for the same rep and label.
    """
    from gtm.modules.meetings.work import hidden_ids

    rows = (
        await session.execute(
            select(
                Meeting.id,
                Meeting.scheduled_at,
                Meeting.status,
                Meeting.company_id,
                Meeting.deal_id,
                Meeting.external_source,
                Meeting.owner_user_id,
                Meeting.attendees,
            ).where(
                Meeting.scheduled_at >= period.start,
                Meeting.scheduled_at < period.end,
                Meeting.id.not_in(hidden_ids()),
            )
        )
    ).all()
    happened = [row for row in rows if meeting_happened(row)]
    deduped = dedupe_meetings_across_sources(happened)
    if rep_id is None:
        return len(deduped)

    credited = await credited_ae_by_meeting(session, deduped)
    return sum(1 for row in deduped if rep_id in meeting_rep_ids(row, credited=credited))


async def total_touchpoints(
    session: AsyncSession, rep_id: Optional[UUID], period: Period
) -> int:
    calls = await calls_connected(session, rep_id, period)
    emails = await emails_sent(session, rep_id, period)
    liw = await linkedin_whatsapp_touches(session, rep_id, period)
    meetings = await meetings_done(session, rep_id, period)
    return calls + emails + liw + meetings


async def crm_updates(
    session: AsyncSession, rep_id: Optional[UUID], period: Period
) -> int:
    """
    Count of stage / amount / close date / MEDDPICC / contact edits made
    by the rep. Reads activities of type 'field_change' or 'stage_change'
    or 'qualification_update'.
    """
    stmt = select(func.count(Activity.id)).where(
        Activity.type.in_(["field_change", "stage_change", "qualification_update"]),
        Activity.created_at >= period.start,
        Activity.created_at < period.end,
        _activity_rep_filter(rep_id),
    )
    return (await session.execute(stmt)).scalar_one() or 0


# ── Outcome metrics (read from deal_stage_history) ───────────────────────────


async def _entered_stage_count(
    session: AsyncSession,
    rep_id: Optional[UUID],
    period: Period,
    to_stage: str | tuple[str, ...],
) -> int:
    stages = (to_stage,) if isinstance(to_stage, str) else to_stage
    stmt = (
        select(func.count(distinct(DealStageHistory.deal_id)))
        .join(Deal, Deal.id == DealStageHistory.deal_id)
        .where(
            DealStageHistory.to_stage.in_(stages),
            DealStageHistory.changed_at >= period.start,
            DealStageHistory.changed_at < period.end,
            _deal_rep_filter(rep_id),
        )
    )
    return (await session.execute(stmt)).scalar_one() or 0


async def demos_booked(session, rep_id, period):
    return await _entered_stage_count(session, rep_id, period, ("discovery_scheduled", "demo_scheduled"))


async def demos_done(session, rep_id, period):
    return await _entered_stage_count(session, rep_id, period, ("discovery_done", "demo_done"))


async def qualified_leads(session, rep_id, period):
    return await _entered_stage_count(session, rep_id, period, "qualified_lead")


async def pocs_procured(session, rep_id, period):
    # Deals entering POC AGREED or POC WIP within the period.
    stmt = (
        select(func.count(distinct(DealStageHistory.deal_id)))
        .join(Deal, Deal.id == DealStageHistory.deal_id)
        .where(
            DealStageHistory.to_stage.in_(["poc_agreed", "poc_wip"]),
            DealStageHistory.changed_at >= period.start,
            DealStageHistory.changed_at < period.end,
            _deal_rep_filter(rep_id),
        )
    )
    return (await session.execute(stmt)).scalar_one() or 0


async def pocs_done(session, rep_id, period):
    return await _entered_stage_count(session, rep_id, period, "poc_done")


async def closed_won(session, rep_id, period):
    return await _entered_stage_count(session, rep_id, period, "closed_won")


async def closed_lost(session, rep_id, period):
    return await _entered_stage_count(session, rep_id, period, "closed_lost")


async def disqualified(session, rep_id, period):
    return await _entered_stage_count(session, rep_id, period, "not_a_fit")


async def closed_won_value(
    session: AsyncSession, rep_id: Optional[UUID], period: Period
) -> Decimal:
    # Distinct-deal subquery, NOT a join: a deal that re-entered closed_won
    # within the window has multiple history rows, and the old join summed its
    # value once per row. Keeps the count (closed_won) and the value on the
    # same dedupe rule.
    won_deal_ids = (
        select(DealStageHistory.deal_id)
        .where(
            DealStageHistory.to_stage == "closed_won",
            DealStageHistory.changed_at >= period.start,
            DealStageHistory.changed_at < period.end,
        )
        .distinct()
    )
    stmt = select(func.coalesce(func.sum(Deal.value), 0)).where(
        Deal.id.in_(won_deal_ids),
        _deal_rep_filter(rep_id),
    )
    return Decimal((await session.execute(stmt)).scalar_one() or 0)


# ── Efficiency metrics ───────────────────────────────────────────────────────


def _safe_ratio(numer: float, denom: float) -> float:
    return round(numer / denom, 4) if denom else 0.0


async def connect_rate(session, rep_id, period) -> float:
    made = await calls_made(session, rep_id, period)
    connected = await calls_connected(session, rep_id, period)
    return _safe_ratio(connected, made)


async def reply_rate(session, rep_id, period, lookback_days: int = 30) -> float:
    sent = await emails_sent(session, rep_id, period)
    replied = await emails_replied_to(session, rep_id, period, lookback_days)
    return _safe_ratio(replied, sent)


async def demo_show_up_rate(session, rep_id, period) -> float:
    booked = await demos_booked(session, rep_id, period)
    done = await demos_done(session, rep_id, period)
    return _safe_ratio(done, booked)


async def overall_win_rate(session, rep_id, period) -> float:
    won = await closed_won(session, rep_id, period)
    lost = await closed_lost(session, rep_id, period)
    return _safe_ratio(won, won + lost)


async def avg_cycle_time_days(session, rep_id, period) -> float:
    """
    Days from first activity to Closed Won, for deals that closed-won in
    the period. Uses the earliest `deal_stage_history.changed_at` as first
    activity (that's the backfill-current row for pre-existing deals, and
    the creation row for new ones).
    """
    first_seen = (
        select(
            DealStageHistory.deal_id.label("deal_id"),
            func.min(DealStageHistory.changed_at).label("first_at"),
        )
        .group_by(DealStageHistory.deal_id)
        .subquery()
    )
    won = (
        select(
            DealStageHistory.deal_id.label("deal_id"),
            DealStageHistory.changed_at.label("won_at"),
        )
        .where(
            DealStageHistory.to_stage == "closed_won",
            DealStageHistory.changed_at >= period.start,
            DealStageHistory.changed_at < period.end,
        )
        .subquery()
    )
    stmt = (
        select(
            func.avg(
                func.extract("epoch", won.c.won_at - first_seen.c.first_at) / 86400.0
            )
        )
        .select_from(won)
        .join(first_seen, first_seen.c.deal_id == won.c.deal_id)
        .join(Deal, Deal.id == won.c.deal_id)
        .where(_deal_rep_filter(rep_id))
    )
    avg_days = (await session.execute(stmt)).scalar_one()
    return float(avg_days or 0.0)


async def touches_per_won(session, rep_id, period) -> float:
    won = await closed_won(session, rep_id, period)
    total = await total_touchpoints(session, rep_id, period)
    return _safe_ratio(total, won)


# ── Stage conversion (for the funnel grid) ───────────────────────────────────
#
# "Deals" on a stage-move row counts the literal, direct from_stage -> to_stage
# hop recorded in deal_stage_history during the period — not "entered
# from_stage" and not "entered to_stage via any path". This is deliberately
# the narrowest of the three possible readings: it's exactly the deals a rep
# would point to and say "yes, that one moved from A straight to B this
# month" — so the row's own count and its click-through popup always agree.


def stage_history_with_lag():
    """Every deal_stage_history row, plus (via a window function) the
    changed_at of that SAME deal's immediately preceding row. Unfiltered —
    filtering must happen in the outer query, never here, or the window
    would be computed over the wrong (already-narrowed) set of rows and
    "entered_from_at" would silently point at the wrong prior transition.
    """
    return select(
        DealStageHistory.deal_id.label("deal_id"),
        DealStageHistory.from_stage.label("from_stage"),
        DealStageHistory.to_stage.label("to_stage"),
        DealStageHistory.changed_at.label("moved_at"),
        func.lag(DealStageHistory.changed_at)
        .over(partition_by=DealStageHistory.deal_id, order_by=DealStageHistory.changed_at)
        .label("entered_from_at"),
    ).subquery()


async def stage_move_rows(
    session: AsyncSession,
    period: Period,
    from_stage: str,
    to_stage: str,
    rep_id: Optional[UUID] = None,
):
    """The actual deals behind a stage-move row: every deal that made the
    direct from_stage -> to_stage hop during the period, with when it
    entered from_stage right before that move. Shared by the metric
    calculation and the drilldown endpoint so the two can never disagree.
    """
    hist = stage_history_with_lag()
    stmt = (
        select(
            hist.c.deal_id,
            hist.c.entered_from_at,
            hist.c.moved_at,
            Deal.name.label("deal_name"),
            Deal.value.label("value"),
        )
        .select_from(hist)
        .join(Deal, Deal.id == hist.c.deal_id)
        .where(
            hist.c.from_stage == from_stage,
            hist.c.to_stage == to_stage,
            hist.c.moved_at >= period.start,
            hist.c.moved_at < period.end,
            Deal.deleted_at.is_(None), real_deal(),
            Deal.pipeline_type == "deal",
            _deal_rep_filter(rep_id),
        )
    )
    return (await session.execute(stmt)).all()


async def spilled_pipeline_rows(
    session: AsyncSession,
    period: Period,
    from_stages: list[str],
    to_stages: list[str],
    rep_id: Optional[UUID] = None,
):
    """Every deal that moved from one of `from_stages` (active pipeline) to
    one of `to_stages` (exit/parked/dead) during the period — "Spilled
    Pipeline": deals falling out of active motion, not a single from->to
    pair. Same stage_history_with_lag shape as stage_move_rows so the two
    drilldowns and their median/day math never disagree."""
    hist = stage_history_with_lag()
    stmt = (
        select(
            hist.c.deal_id,
            hist.c.entered_from_at,
            hist.c.moved_at,
            hist.c.from_stage,
            hist.c.to_stage,
            Deal.name.label("deal_name"),
            Deal.value.label("value"),
        )
        .select_from(hist)
        .join(Deal, Deal.id == hist.c.deal_id)
        .where(
            hist.c.from_stage.in_(from_stages),
            hist.c.to_stage.in_(to_stages),
            hist.c.moved_at >= period.start,
            hist.c.moved_at < period.end,
            Deal.deleted_at.is_(None), real_deal(),
            Deal.pipeline_type == "deal",
            _deal_rep_filter(rep_id),
        )
    )
    return (await session.execute(stmt)).all()


async def exit_stage_counts(
    session: AsyncSession,
    period: Period,
    to_stages: list[str],
    rep_id: Optional[UUID] = None,
    from_stages: Optional[list[str]] = None,
) -> dict[str, tuple[int, float]]:
    """Per-stage (deal count, total value) for every move INTO one of
    `to_stages` during the period — one grouped query, not `len(to_stages)`
    separate ones. With `from_stages`, only moves out of those stages count:
    the Funnel's Spilled Pipeline passes the pipeline stages, so a deal
    created straight into an exit stage (from_stage NULL) isn't counted in
    the bar when the list it opens (spilled_pipeline_rows) leaves it out.
    """
    stmt = (
        select(
            DealStageHistory.to_stage,
            func.count(DealStageHistory.id),
            func.coalesce(func.sum(Deal.value), 0),
        )
        .select_from(DealStageHistory)
        .join(Deal, Deal.id == DealStageHistory.deal_id)
        .where(
            DealStageHistory.to_stage.in_(to_stages),
            DealStageHistory.from_stage.in_(from_stages) if from_stages is not None else true(),
            DealStageHistory.changed_at >= period.start,
            DealStageHistory.changed_at < period.end,
            Deal.deleted_at.is_(None), real_deal(),
            Deal.pipeline_type == "deal",
            _deal_rep_filter(rep_id),
        )
        .group_by(DealStageHistory.to_stage)
    )
    rows = (await session.execute(stmt)).all()
    return {to_stage: (count, float(total)) for to_stage, count, total in rows}


async def stage_occupancy_at(
    session: AsyncSession,
    at: datetime,
    stage: str,
    rep_id: Optional[UUID] = None,
) -> int:
    """How many (live, open) deals were sitting in `stage` at the instant
    `at` — reconstructed from history as each deal's to_stage on its most
    recent transition strictly before `at`. Used as the Conversion %
    denominator: "of who was already there when the period began, what
    fraction moved forward this period."
    """
    last_before = (
        select(
            DealStageHistory.deal_id.label("deal_id"),
            func.max(DealStageHistory.changed_at).label("max_at"),
        )
        .where(DealStageHistory.changed_at < at)
        .group_by(DealStageHistory.deal_id)
        .subquery()
    )
    stage_at = (
        select(
            DealStageHistory.deal_id.label("deal_id"),
            DealStageHistory.to_stage.label("stage_at"),
        )
        .join(
            last_before,
            and_(
                DealStageHistory.deal_id == last_before.c.deal_id,
                DealStageHistory.changed_at == last_before.c.max_at,
            ),
        )
        .subquery()
    )
    stmt = (
        select(func.count(stage_at.c.deal_id))
        .select_from(stage_at)
        .join(Deal, Deal.id == stage_at.c.deal_id)
        .where(
            stage_at.c.stage_at == stage,
            Deal.deleted_at.is_(None), real_deal(),
            Deal.pipeline_type == "deal",
            _deal_rep_filter(rep_id),
        )
    )
    return (await session.execute(stmt)).scalar() or 0


def median_days_of(rows) -> Optional[float]:
    durations = [
        (r.moved_at - r.entered_from_at).total_seconds() / 86400.0
        for r in rows
        if r.entered_from_at is not None
    ]
    if not durations:
        return None
    durations.sort()
    mid = len(durations) // 2
    if len(durations) % 2:
        return durations[mid]
    return (durations[mid - 1] + durations[mid]) / 2




# ── Pipeline delta (for scorecard Pipeline block) ────────────────────────────


async def pipeline_delta(
    session: AsyncSession, rep_id: Optional[UUID], period: Period
) -> dict:
    """New opportunities created this period, and deals moved to NOT FIT / CLOSED LOST."""
    created_stmt = select(func.count(Deal.id), func.coalesce(func.sum(Deal.value), 0)).where(
        Deal.created_at >= period.start,
        Deal.created_at < period.end,
        _deal_rep_filter(rep_id),
    )
    created_count, created_value = (await session.execute(created_stmt)).one()

    lost_or_nf = (
        select(func.count(distinct(DealStageHistory.deal_id)))
        .join(Deal, Deal.id == DealStageHistory.deal_id)
        .where(
            DealStageHistory.to_stage.in_(["not_a_fit", "closed_lost"]),
            DealStageHistory.changed_at >= period.start,
            DealStageHistory.changed_at < period.end,
            _deal_rep_filter(rep_id),
        )
    )
    lost_count = (await session.execute(lost_or_nf)).scalar_one() or 0
    return {
        "created_count": created_count or 0,
        "created_value": float(created_value or 0),
        "exited_count": lost_count,
    }


# ── Stuck-deal detection (for Deal Health + At-risk block) ───────────────────


async def stuck_deals(
    session: AsyncSession,
    stuck_thresholds_days: dict[str, int],
    rep_id: Optional[UUID] = None,
    now: Optional[datetime] = None,
) -> list[dict]:
    """
    Open deals whose current stage dwell exceeds the workspace threshold.

    Dwell is measured from ``Deal.stage_entered_at`` — the same field the
    board computes "days in stage" from — with the latest stage-history row
    only as a fallback for legacy deals. The old version used ONLY
    ``max(history.changed_at)``, which diverged from the board exactly on
    deals moved by paths that skipped history (now instrumented, but the
    historical rows remain), so a deal could be "stuck" on the scorecard and
    fresh on the board at the same time.

    Dwell is counted in BUSINESS days (Mon-Fri) via ``business_days_between``
    — the thresholds are documented as business days, and the board's
    ``is_stalled`` flag uses the same helper, so the two surfaces agree.
    """
    now = now or datetime.utcnow()
    latest = (
        select(
            DealStageHistory.deal_id.label("deal_id"),
            func.max(DealStageHistory.changed_at).label("entered_at"),
        )
        .group_by(DealStageHistory.deal_id)
        .subquery()
    )
    stmt = (
        select(
            Deal.id,
            Deal.name,
            Deal.stage,
            func.coalesce(Deal.stage_entered_at, latest.c.entered_at, Deal.created_at).label("entered_at"),
        )
        .select_from(Deal)
        .outerjoin(latest, latest.c.deal_id == Deal.id)
        .where(
            Deal.stage.in_(list(stuck_thresholds_days.keys())),
            Deal.deleted_at.is_(None), real_deal(),
            _deal_rep_filter(rep_id),
        )
    )
    rows = (await session.execute(stmt)).all()
    out: list[dict] = []
    for r in rows:
        threshold = stuck_thresholds_days.get(r.stage)
        if threshold is None:
            continue
        if r.entered_at is None:
            continue
        dwell_days = business_days_between(r.entered_at, now)
        if dwell_days > threshold:
            out.append(
                {
                    "deal_id": str(r.id),
                    "deal_name": r.name,
                    "stage": r.stage,
                    "dwell_days": dwell_days,
                    "threshold_days": threshold,
                    "over_by_days": dwell_days - threshold,
                }
            )
    out.sort(key=lambda d: d["over_by_days"], reverse=True)
    return out


# ── RAG computation ──────────────────────────────────────────────────────────


def compute_rag(attainment_pct: float, bands: dict) -> str:
    if attainment_pct >= bands.get("green_min", 1.0):
        return "green"
    if attainment_pct >= bands.get("amber_min", 0.7):
        return "amber"
    return "red"
