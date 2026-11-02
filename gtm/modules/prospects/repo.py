"""Prospect queries: the legacy Prospects list rules, ported so totals and counts match.

See legacy app/repositories/contact.py ``_filtered_statements``. Everyone on
the team sees every prospect (can_view_all_prospects is always true there).
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import Select, String, and_, case, cast, column, false, func, or_, select, table
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from gtm.modules.accounts.marketing import MARKETING, outside_marketing_only
from gtm.modules.accounts.models import AccountRecord as A
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES
from gtm.modules.marketing.channels import channel_clause
from gtm.modules.prospects import followups
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.modules.prospects.vocabulary import (
    GENERIC_LAST_NAME_TOKENS,
    MANUAL_SOURCES,
    NOISE_SOURCES,
    NOT_CONTACTED,
    ROLE_EMAIL_PATTERNS,
    UNREVIEWED,
)
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.rules import EMAIL_ELSEWHERE, SENDABLE_GRADES, UNSENDABLE_EMAIL_STATUSES
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.modules.timeline.pace import late_before
from gtm.modules.timeline.rollup import late_people
from gtm.platform.domains import PERSONAL_MAIL
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

UNASSIGNED = "__unassigned__"
EMPTY = "__empty__"
UNSET = "unset"
NO_ACCOUNT_STATUS = "none"
NO_ROLE = "none"
NOT_PROSPECTED = "none"
MARKED_DO_NOT_CONTACT = "do_not_contact"

_activities = table(
    "activities", column("id"), column("contact_id"), column("type"), column("call_id"), column("created_at")
)


@dataclass(frozen=True)
class ProspectFilters:
    q: str | None = None
    mine_for: uuid.UUID | None = None
    owner_ids: tuple[str, ...] = ()  # either slot, AE or SDR
    ae_ids: tuple[str, ...] = ()
    sdr_ids: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()  # the prospect's own status
    account_statuses: tuple[str, ...] = ()  # the account's status
    personas: tuple[str, ...] = ()
    buying_roles: tuple[str, ...] = ()
    prospect_statuses: tuple[str, ...] = ()
    sequence_statuses: tuple[str, ...] = ()
    call_outcomes: tuple[str, ...] = ()
    linkedin_statuses: tuple[str, ...] = ()
    email_states: tuple[str, ...] = ()
    events: tuple[str, ...] = ()
    channels: tuple[str, ...] = ()
    account_id: uuid.UUID | None = None
    # late: a campaign step more than a working day past due and not done.
    outreach: str | None = None
    origin: str | None = None  # None: sales only; "marketing"; "all"
    followup: str | None = None  # "today" | "overdue" | "week"
    calls: str | None = None  # "never" | "3plus"
    phone: str | None = None  # "has" | "missing"
    needs_data: bool = False
    campaign: str | None = None  # "in"
    meetings_booked: bool = False
    emails_opened: bool = False
    tz: str = "UTC"
    ids: tuple[uuid.UUID, ...] = ()


def call_attempts():
    """Distinct calls since the current SDR took the prospect (an Aircall call spawns several rows)."""
    since_sdr = or_(P.sdr_assigned_at.is_(None), _activities.c.created_at >= P.sdr_assigned_at)
    return (
        select(func.count(func.distinct(func.coalesce(_activities.c.call_id, cast(_activities.c.id, String)))))
        .where(_activities.c.contact_id == P.id, _activities.c.type == "call", since_sdr)
        .correlate(P)
        .scalar_subquery()
    )


TOUCH_TYPES = ("call", "email", "linkedin")


def last_touch():
    """The latest call, email or LinkedIn touch in the activity log, as the classic list shows it."""
    return (
        select(func.max(_activities.c.created_at))
        .where(_activities.c.contact_id == P.id, _activities.c.type.in_(TOUCH_TYPES))
        .correlate(P)
        .scalar_subquery()
    )


def day_bounds(tz: str, days: int = 1) -> tuple[datetime, datetime]:
    """Start of today and of `days` later in the user's zone, as naive UTC like the database."""
    try:
        zone = ZoneInfo(tz)
    except (KeyError, ValueError):
        zone = ZoneInfo("UTC")
    start = datetime.combine(datetime.now(zone).date(), time.min, zone)
    end = start + timedelta(days=days)
    return start.astimezone(timezone.utc).replace(tzinfo=None), end.astimezone(timezone.utc).replace(tzinfo=None)


def _uuids(values: tuple[str, ...]) -> list[uuid.UUID]:
    return [uuid.UUID(v) for v in values if re.fullmatch(r"[0-9a-fA-F-]{36}", v)]


def _people(values: tuple[str, ...], slot) -> list:
    ids = _uuids(values)
    clauses = [slot.in_(ids)] if ids else []
    if UNASSIGNED in values:
        clauses.append(slot.is_(None))
    return clauses


def _with_empty(values: tuple[str, ...], col, empty_token: str, empty_values: tuple[str, ...] = ("",)):
    named = [v for v in values if v != empty_token]
    clauses = [col.in_(named)] if named else []
    if empty_token in values:
        clauses.append(or_(col.is_(None), col.in_(empty_values)))
    return or_(*clauses) if clauses else None


def _hygiene():
    """Automated noise stays out of the list unless a person added the prospect on purpose."""
    data = P.enrichment_data
    manual = or_(*[data.contains({"source": source}) for source in MANUAL_SOURCES])
    email = func.lower(func.coalesce(P.email, ""))
    role_mailbox = and_(P.email.is_not(None), or_(*[email.like(pattern) for pattern in ROLE_EMAIL_PATTERNS]))
    placeholder_name = and_(
        func.lower(func.coalesce(P.last_name, "")).in_(GENERIC_LAST_NAME_TOKENS),
        or_(P.title.is_(None), P.title == ""),
        or_(P.linkedin_url.is_(None), P.linkedin_url == ""),
    )
    # NULL-safe on purpose: a prospect with no enrichment_data must pass.
    not_noise_source = or_(data.is_(None), and_(*[~data.contains({"source": source}) for source in NOISE_SOURCES]))
    real = and_(~email.like("zippy+%@beacon.li"), ~role_mailbox, ~placeholder_name, not_noise_source)
    return or_(manual, real)


def _search(q: str):
    """Broad search over name, email, phone, title and company, with a relevance rank."""
    lowered = " ".join(q.lower().split())
    escaped = lowered.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    digits = re.sub(r"\D+", "", q)
    tokens = [t for t in re.findall(r"[a-z0-9@.+'-]+", lowered) if t]
    first, last = func.lower(func.coalesce(P.first_name, "")), func.lower(func.coalesce(P.last_name, ""))
    email, title = func.lower(func.coalesce(P.email, "")), func.lower(func.coalesce(P.title, ""))
    company = func.lower(func.coalesce(A.name, ""))
    full = func.lower(func.trim(func.concat(func.coalesce(P.first_name, ""), " ", func.coalesce(P.last_name, ""))))
    reverse = func.lower(func.trim(func.concat(func.coalesce(P.last_name, ""), " ", func.coalesce(P.first_name, ""))))
    phone = func.regexp_replace(func.coalesce(P.phone, ""), r"[^0-9]", "", "g")
    blob = func.concat_ws(" ", first, last, email, func.lower(func.coalesce(P.phone, "")), title, company)

    exact_name = or_(full == lowered, reverse == lowered)
    email_exact = email == lowered if "@" in lowered else false()
    email_prefix = email.like(f"{escaped}%", escape="\\")
    phone_match = phone.like(f"%{digits}%") if len(digits) >= 4 else false()
    first_last = (
        and_(first.like(f"{tokens[0]}%"), last.like(f"{tokens[-1]}%")) if len(tokens) >= 2 else false()
    )
    every_token = and_(*[blob.like(f"%{t}%") for t in tokens]) if tokens else false()
    matches = or_(exact_name, email_exact, phone_match, first_last, email_prefix, every_token)
    rank = case(
        (exact_name, 0),
        (email_exact, 1),
        (phone == digits if len(digits) >= 4 else false(), 2),
        (first_last, 3),
        (full.like(f"{escaped}%", escape="\\"), 4),
        (email_prefix, 5),
        (company.like(f"{escaped}%", escape="\\"), 6),
        else_=9,
    )
    return matches, rank


def _in_campaign():
    return P.id.in_(select(EnrollmentRecord.contact_id).where(EnrollmentRecord.status.in_(OPEN_ENROLLMENT)))


def _has(column):
    return and_(column.is_not(None), column != "")


def sendable_email():
    """The same rule as ``sequences.rules.can_be_emailed``, for filtering: no grade counts as B."""
    return and_(
        P.email.is_not(None),
        P.email != "",
        func.split_part(func.lower(P.email), "@", 2).not_in(tuple(PERSONAL_MAIL)),
        or_(P.email_grade.is_(None), P.email_grade.in_(tuple(SENDABLE_GRADES))),
        func.coalesce(P.email_status, "unknown").not_in(tuple(UNSENDABLE_EMAIL_STATUSES)),
        P.do_not_contact.is_not(True),
    )


def _prospecting_clause(values: tuple[str, ...]):
    named = [v for v in values if v not in (NOT_PROSPECTED, MARKED_DO_NOT_CONTACT)]
    clauses = [P.prospect_status.in_(named)] if named else []
    if NOT_PROSPECTED in values:
        clauses.append(P.prospect_status.is_(None))
    if MARKED_DO_NOT_CONTACT in values:
        clauses.append(P.do_not_contact.is_(True))
    return or_(*clauses)


def origin_gate(marketing_view: bool):
    """Marketing Inbound's people: a prospect with the marketing mark, or anyone at a marketing-only account. The
    default list leaves them out, bar unmarked people at an old account an SDR worked (accounts/marketing.py)."""
    if marketing_view:
        return or_(P.lead_origin == MARKETING, A.lead_origin == MARKETING)
    return and_(or_(P.lead_origin.is_(None), P.lead_origin != MARKETING), outside_marketing_only())


def apply_filters(stmt: Select, f: ProspectFilters) -> Select:
    if f.ids:
        stmt = stmt.where(P.id.in_(f.ids))
    if f.account_id:
        stmt = stmt.where(P.company_id == f.account_id)
    if f.outreach == "late":
        stmt = stmt.where(P.id.in_(late_people(late_before(utc_now_naive()))))
    account_statuses = tuple(s.lower() for s in f.account_statuses)
    if account_statuses:
        named = [s for s in account_statuses if s != NO_ACCOUNT_STATUS]
        clauses = [A.account_status.in_(named)] if named else []
        if NO_ACCOUNT_STATUS in account_statuses:
            clauses.append(and_(P.company_id.is_not(None), A.account_status.is_(None)))
        stmt = stmt.where(or_(*clauses))
    if not f.account_id:
        # Marketing leads live on their own list; "all" shows both.
        if f.origin != "all":
            stmt = stmt.where(origin_gate(f.origin == "marketing"))
        # Prospects of parked accounts leave the queue unless that status is asked for.
        if not any(s in INACTIVE_STATUSES for s in account_statuses):
            stmt = stmt.where(or_(P.company_id.is_(None), A.account_status.is_(None), A.account_status.not_in(INACTIVE_STATUSES)))
        stmt = stmt.where(_hygiene())
    # A deleted account's prospects are out everywhere.
    stmt = stmt.where(or_(P.company_id.is_(None), A.deleted_at.is_(None)))

    if f.q and f.q.strip():
        stmt = stmt.where(_search(f.q.strip())[0])
    elif f.mine_for:
        # Search is global so a rep can find any prospect before claiming it.
        stmt = stmt.where(or_(P.assigned_to_id == f.mine_for, P.sdr_id == f.mine_for))

    for values, col, empty, empties in (
        (f.statuses, P.account_status, UNSET, ("",)),
        (f.personas, P.persona, "unknown", ("", "unknown")),
        (f.buying_roles, P.buying_role, NO_ROLE, ("",)),
        (f.call_outcomes, P.call_disposition, UNREVIEWED, ("",)),
        (f.linkedin_statuses, P.linkedin_status, NOT_CONTACTED, ("", "none")),
    ):
        clause = _with_empty(tuple(values), col, empty, empties) if values else None
        if clause is not None:
            stmt = stmt.where(clause)
    if f.prospect_statuses:
        stmt = stmt.where(_prospecting_clause(f.prospect_statuses))
    if f.sequence_statuses:
        stmt = stmt.where(P.sequence_status.in_(f.sequence_statuses))
    if f.channels:
        stmt = stmt.where(channel_clause(P.marketing_channel, f.channels))
    if f.events:
        named = [e for e in f.events if e != EMPTY]
        events = [P.events.overlap(named)] if named else []
        if EMPTY in f.events:
            events.append(func.cardinality(P.events) == 0)
        stmt = stmt.where(or_(*events))
    email_clauses = {
        "has_email": and_(P.email.is_not(None), P.email != ""),
        "missing_email": or_(P.email.is_(None), P.email == ""),
        "verified": P.email_verified.is_(True),
        "unverified": P.email_verified.is_(False),
        "elsewhere": P.email_status == EMAIL_ELSEWHERE,
        "sendable": sendable_email(),
        "do_not_send": and_(P.email.is_not(None), P.email != "", ~sendable_email()),
    }
    chosen = [email_clauses[s] for s in f.email_states if s in email_clauses]
    if chosen:
        stmt = stmt.where(or_(*chosen))
    for values, slot in ((f.ae_ids, P.assigned_to_id), (f.sdr_ids, P.sdr_id)):
        clauses = _people(values, slot)
        if clauses:
            stmt = stmt.where(or_(*clauses))
    if f.owner_ids:
        ids = _uuids(f.owner_ids)
        owners = [or_(P.assigned_to_id.in_(ids), P.sdr_id.in_(ids))] if ids else []
        if UNASSIGNED in f.owner_ids:
            # Unowned means neither slot is filled.
            owners.append(and_(P.assigned_to_id.is_(None), P.sdr_id.is_(None)))
        stmt = stmt.where(or_(*owners))
    if f.followup:
        start, end = day_bounds(f.tz)
        window = {
            "today": and_(P.next_followup_at >= start, P.next_followup_at < end),
            "overdue": P.next_followup_at < start,
            "week": and_(P.next_followup_at >= start, P.next_followup_at < day_bounds(f.tz, 7)[1]),
        }.get(f.followup)
        if window is not None:
            stmt = stmt.where(window, ~followups.handled(P.__table__, datetime.utcnow()))
    if f.phone == "has":
        stmt = stmt.where(_has(P.phone))
    elif f.phone == "missing":
        stmt = stmt.where(~_has(P.phone))
    if f.needs_data:
        stmt = stmt.where(P.do_not_contact.is_(False), or_(~_has(P.email), ~_has(P.linkedin_url), ~_has(P.title)))
    if f.campaign == "in":
        stmt = stmt.where(_in_campaign())
    if f.calls == "never":
        stmt = stmt.where(call_attempts() == 0)
    elif f.calls == "3plus":
        stmt = stmt.where(call_attempts() >= 3)
    if f.meetings_booked:
        stmt = stmt.where(P.sequence_status == "meeting_booked")
    if f.emails_opened:
        stmt = stmt.where(P.email_open_count > 0)
    return stmt


def visible(f: ProspectFilters) -> Select:
    return apply_filters(select(P).outerjoin(A, A.id == P.company_id), f)


SORTS = {
    "recent": lambda: (P.created_at.desc(), P.id.desc()),
    "name_asc": lambda: (func.lower(func.concat(P.first_name, " ", P.last_name)).asc(), P.id.desc()),
    "name_desc": lambda: (func.lower(func.concat(P.first_name, " ", P.last_name)).desc(), P.id.desc()),
    "company_asc": lambda: (func.lower(func.coalesce(A.name, "")).asc(), P.id.desc()),
    "company_desc": lambda: (func.lower(func.coalesce(A.name, "")).desc(), P.id.desc()),
    "touched": lambda: (last_touch().desc().nulls_last(), P.id.desc()),
    "touched_asc": lambda: (last_touch().asc().nulls_first(), P.id.desc()),
    "followup": lambda: (P.next_followup_at.asc().nulls_last(), P.id.desc()),
}


async def list_page(session: AsyncSession, f: ProspectFilters, sort: str, limit: int, offset: int):
    filtered = visible(f)
    total = await session.scalar(select(func.count()).select_from(filtered.order_by(None).subquery()))
    order = SORTS.get(sort, SORTS["recent"])()
    if f.q and f.q.strip() and sort == "recent":
        order = (_search(f.q.strip())[1].asc(), *order)
    owner, sdr = aliased(UserRecord), aliased(UserRecord)
    stmt = (
        filtered.add_columns(A.name, A.domain, A.additional_domains, A.account_status, owner, sdr, call_attempts(), last_touch())
        .outerjoin(owner, owner.id == P.assigned_to_id)
        .outerjoin(sdr, sdr.id == P.sdr_id)
        .order_by(*order)
        .limit(limit)
        .offset(offset)
    )
    return (await session.execute(stmt)).all(), int(total or 0)


async def summarize(session: AsyncSession, f: ProspectFilters) -> dict[str, int]:
    start, end = day_bounds(f.tz)
    sub = (
        visible(f)
        .with_only_columns(P.id, P.next_followup_at, P.sequence_status, P.email_open_count, P.email, P.prospect_status, _in_campaign().label("in_campaign"), call_attempts().label("calls"),
                           # Checked only where there's a follow-up: a met one isn't due or overdue.
                           case((P.next_followup_at.is_(None), false()), else_=followups.handled(P.__table__, datetime.utcnow())).label("followup_done"))
        .order_by(None)
        .subquery()
    )
    row = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(and_(sub.c.next_followup_at >= start, sub.c.next_followup_at < end, ~sub.c.followup_done)),
                func.count().filter(and_(sub.c.next_followup_at < start, ~sub.c.followup_done)),
                func.count().filter(sub.c.calls == 0),
                func.count().filter(sub.c.calls >= 3),
                func.count().filter(sub.c.sequence_status == "meeting_booked"),
                func.count().filter(sub.c.email_open_count > 0),
                func.count().filter(or_(sub.c.email.is_(None), sub.c.email == "")),
                func.count().filter(sub.c.in_campaign),
                func.count().filter(sub.c.prospect_status == "pending_review"),
            ).select_from(sub)
        )
    ).one()
    keys = ("total", "followups_today", "overdue", "never_called", "called_3_plus", "meetings_booked", "emails_opened", "missing_email", "in_campaign", "waiting_review")
    return dict(zip(keys, (int(value or 0) for value in row)))
