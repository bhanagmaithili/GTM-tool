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

from sqlalchemy import Select, String, and_, cast, column, exists, false, func, or_, select, table
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from gtm.modules.accounts.marketing import MARKETING, outside_marketing_only
from gtm.modules.accounts.partner_only import in_this_workspace, partner_owned, partner_unowned
from gtm.modules.accounts import lifecycle as account_lifecycle
from gtm.modules.accounts.models import AccountRecord as A
from gtm.modules.accounts.models import CompanyWorkspaceRecord as WS
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES
from gtm.modules.marketing.channels import channel_clause
from gtm.modules.prospects.ceo import is_ceo_sql
from gtm.modules.prospects import deciders, followups, lifecycle, zone_trust
from gtm.modules.prospects.designation import clause as designation_clause
from gtm.modules.rep_tags.filters import person_tagged
from gtm.modules.prospects.models import ProspectRecord as P
from gtm.modules.prospects.search import search as _search
from gtm.modules.prospects.vocabulary import (
    GENERIC_LAST_NAME_TOKENS,
    MANUAL_SOURCES,
    NOISE_SOURCES,
    NOT_CONTACTED,
    ROLE_EMAIL_PATTERNS,
    UNREVIEWED,
)
from gtm.modules.sequences.rules import EMAIL_ELSEWHERE, SENDABLE_GRADES, UNSENDABLE_EMAIL_STATUSES
from gtm.modules.timeline.pace import late_before
from gtm.modules.timeline.rollup import late_people
from gtm.platform.domains import PERSONAL_MAIL
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

UNASSIGNED = "__unassigned__"
EMPTY = "__empty__"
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
    exact: bool = False  # a pasted list of two or more names means those accounts, not words inside titles
    mine_for: uuid.UUID | None = None
    owner_ids: tuple[str, ...] = ()  # either slot, AE or SDR
    ae_ids: tuple[str, ...] = ()
    sdr_ids: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()  # the prospect's own status, worked out (lifecycle.py)
    account_statuses: tuple[str, ...] = ()  # the account's status
    account_motions: tuple[str, ...] = ()  # the account's motion in the workspace being worked (M1, M2, M4 in Sales; M3, M5 in Partnerships), or "__empty__"
    personas: tuple[str, ...] = ()
    designations: tuple[str, ...] = ()  # job titles, exactly
    tags: tuple[uuid.UUID, ...] = ()  # rep tags (rep_tags/filters.py): they carry one, their own or their account's
    designation_contains: str | None = None  # or a title with these words (designation.py)
    buying_roles: tuple[str, ...] = ()
    prospect_statuses: tuple[str, ...] = ()
    sequence_statuses: tuple[str, ...] = ()
    call_outcomes: tuple[str, ...] = ()
    linkedin_statuses: tuple[str, ...] = ()
    email_states: tuple[str, ...] = ()
    events: tuple[str, ...] = ()
    # Spec 41.1. The zone names come from zones.matching: a filter on time zone, or None for none.
    zone_names: tuple[str, ...] | None = None
    zone_unknown: bool = False
    channels: tuple[str, ...] = ()
    account_id: uuid.UUID | None = None
    # late: a campaign step more than a working day past due and not done.
    outreach: str | None = None
    origin: str | None = None  # None: sales only; "marketing"; "all"
    followup: str | None = None  # "today" | "overdue" | "week"
    calls: str | None = None  # "never": nobody ever | "not_since_sdr" | "3plus"
    phone: str | None = None  # "has" | "missing"
    open_deal: bool = False  # on a live deal someone is working
    ceo: bool = False  # their title says CEO (prospects/ceo.py)
    needs_data: bool = False
    campaign: str | None = None  # "in"
    meetings_booked: bool = False
    emails_opened: bool = False
    tz: str = "UTC"
    ids: tuple[uuid.UUID, ...] = ()
    drilled: bool = False  # a My numbers link: exactly its people, whatever the browsing defaults would hide
    # Spec 51.4: who's looking. Waiting for review then means the prospects they decide (prospects/deciders.py).
    viewer: Actor | None = None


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


def _owned_by(ids) -> object:
    """A person's own people: in Sales by the contact's AE or SDR; in Partnerships by their company's partner owners (46.4)."""
    if workspace.current() == workspace.PARTNER:
        return partner_owned(P.company_id, ids)
    return or_(P.assigned_to_id.in_(ids), P.sdr_id.in_(ids))


def _slot_people(values: tuple[str, ...], sdr: bool) -> list:
    if workspace.current() != workspace.PARTNER:
        return _people(values, P.sdr_id if sdr else P.assigned_to_id)
    ids = _uuids(values)
    return [partner_owned(P.company_id, ids, sdr=sdr)] if ids else []


def _with_empty(values: tuple[str, ...], col, empty_token: str, empty_values: tuple[str, ...] = ("",)):
    named = [v for v in values if v != empty_token]
    clauses = [col.in_(named)] if named else []
    if empty_token in values:
        clauses.append(or_(col.is_(None), col.in_(empty_values)))
    return or_(*clauses) if clauses else None


def _hygiene():
    """Automated noise stays out of the list unless a person added the prospect on purpose."""
    # The source is stored beside the blob (a generated column, 402) so this doesn't read every prospect's enrichment_data; same answer as
    # enrichment_data @> {"source": x} (a source that is a string and equal to x).
    source = P.enrichment_source
    manual = source.in_(MANUAL_SOURCES)
    email = func.lower(func.coalesce(P.email, ""))
    role_mailbox = and_(P.email.is_not(None), or_(*[email.like(pattern) for pattern in ROLE_EMAIL_PATTERNS]))
    placeholder_name = and_(
        func.lower(func.coalesce(P.last_name, "")).in_(GENERIC_LAST_NAME_TOKENS),
        or_(P.title.is_(None), P.title == ""),
        or_(P.linkedin_url.is_(None), P.linkedin_url == ""),
    )
    # NULL-safe on purpose: a prospect with no enrichment_data must pass.
    not_noise_source = or_(source.is_(None), source.not_in(NOISE_SOURCES))
    real = and_(~email.like("zippy+%@beacon.li"), ~role_mailbox, ~placeholder_name, not_noise_source)
    return or_(manual, real)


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


def _prospecting_clause(values: tuple[str, ...], viewer: Actor | None = None):
    named = [v for v in values if v not in (NOT_PROSPECTED, MARKED_DO_NOT_CONTACT)]
    if viewer is not None and deciders.WAITING in named:
        named.remove(deciders.WAITING)
        clauses = [deciders.shows_to(viewer, P, A)]
        if named:
            clauses.append(P.prospect_status.in_(named))
    else:
        clauses = [P.prospect_status.in_(named)] if named else []
    if NOT_PROSPECTED in values:
        clauses.append(P.prospect_status.is_(None))
    if MARKED_DO_NOT_CONTACT in values:
        clauses.append(P.do_not_contact.is_(True))
    return or_(*clauses)


def origin_gate(marketing_view: bool):
    """Marketing Inbound's people: a prospect with the marketing mark, or anyone at a marketing-only account. The sales
    views show everyone else, and those of them with an SDR or an AE of their own: until someone is assigned, a marketing
    lead is only on Marketing Inbound (spec 44.2). Unmarked people at an old account an SDR worked show regardless (accounts/marketing.py)."""
    if marketing_view:
        return or_(P.lead_origin == MARKETING, A.lead_origin == MARKETING)
    return or_(and_(or_(P.lead_origin.is_(None), P.lead_origin != MARKETING), outside_marketing_only()), P.sdr_id.is_not(None), P.assigned_to_id.is_not(None))


def _account_motion_clause(motions: tuple[str, ...]):
    """The account's own motion: on the company in Sales, on its partner row in Partnerships (accounts/motion.py)."""
    real = [m for m in motions if m != "__empty__"]
    if workspace.current() == workspace.PARTNER:
        has = exists().where(WS.company_id == P.company_id, WS.workspace == workspace.PARTNER, WS.motion.in_(real or [""]))
        none = ~exists().where(WS.company_id == P.company_id, WS.workspace == workspace.PARTNER, WS.motion.is_not(None), WS.motion != "")
    else:
        has, none = A.motion.in_(real or [""]), or_(A.motion.is_(None), A.motion == "")
    return or_(has if real else false(), and_(P.company_id.is_not(None), none) if "__empty__" in motions else false())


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
        worked_out = account_lifecycle.worked_out_status()
        clauses = [worked_out.in_(named)] if named else []
        if NO_ACCOUNT_STATUS in account_statuses:
            clauses.append(and_(P.company_id.is_not(None), worked_out.is_(None)))
        stmt = stmt.where(or_(*clauses))
    if f.account_motions:
        stmt = stmt.where(_account_motion_clause(f.account_motions))
    if not f.account_id and not f.drilled:
        # Marketing leads nobody's working live on their own list; "all" shows both. Partnerships owns its people on
        # the company, so its list has no marketing queue.
        if f.origin != "all" and workspace.current() == workspace.SALES:
            stmt = stmt.where(origin_gate(f.origin == "marketing"))
        # Prospects of parked accounts leave the queue unless that status is asked for.
        if not any(s in INACTIVE_STATUSES for s in account_statuses):
            stmt = stmt.where(or_(P.company_id.is_(None), A.account_status.is_(None), A.account_status.not_in(INACTIVE_STATUSES)))
        stmt = stmt.where(_hygiene())
    # A deleted account's prospects are out everywhere.
    stmt = stmt.where(or_(P.company_id.is_(None), A.deleted_at.is_(None)))

    if f.q and f.q.strip():
        stmt = stmt.where(_search(f.q.strip(), f.exact)[0])
    elif f.mine_for:
        # Search is global so a rep can find any prospect before claiming it.
        stmt = stmt.where(_owned_by([f.mine_for]))

    if f.tags and f.viewer:
        stmt = stmt.where(person_tagged(f.viewer.user_id, f.tags, P.id, P.company_id))
    if (title := designation_clause(P.title, f.designations, f.designation_contains)) is not None:
        stmt = stmt.where(title)
    for values, col, empty, empties in (
        (f.personas, P.persona, "unknown", ("", "unknown")),
        (f.buying_roles, P.buying_role, NO_ROLE, ("",)),
        (f.call_outcomes, P.call_disposition, UNREVIEWED, ("",)),
        (f.linkedin_statuses, P.linkedin_status, NOT_CONTACTED, ("", "none")),
    ):
        clause = _with_empty(tuple(values), col, empty, empties) if values else None
        if clause is not None:
            stmt = stmt.where(clause)
    if f.statuses:
        stmt = stmt.where(lifecycle.status_clause(f.statuses))
    if f.prospect_statuses:
        stmt = stmt.where(_prospecting_clause(f.prospect_statuses, f.viewer))
    if f.sequence_statuses:
        stmt = stmt.where(P.sequence_status.in_(f.sequence_statuses))
    if f.channels:
        stmt = stmt.where(channel_clause(P.marketing_channel, f.channels))
    if f.zone_names is not None:
        known = [and_(P.timezone.in_(f.zone_names), zone_trust.source_sql(P) != zone_trust.FALLBACK)] if f.zone_names else []  # a guess is Unknown (53.6)
        if f.zone_unknown:
            known.append(zone_trust.unknown_sql(P))
        stmt = stmt.where(or_(*known) if known else false())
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
    for values, sdr in ((f.ae_ids, False), (f.sdr_ids, True)):
        clauses = _slot_people(values, sdr)
        if clauses:
            stmt = stmt.where(or_(*clauses))
    if f.owner_ids:
        ids = _uuids(f.owner_ids)
        owners = [_owned_by(ids)] if ids else []
        if UNASSIGNED in f.owner_ids:
            # Unowned means neither slot is filled.
            owners.append(partner_unowned(P.company_id) if workspace.current() == workspace.PARTNER else and_(P.assigned_to_id.is_(None), P.sdr_id.is_(None)))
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
        stmt = stmt.where(lifecycle.usable_phone())
    elif f.phone == "missing":
        stmt = stmt.where(~lifecycle.usable_phone())
    if f.open_deal:
        stmt = stmt.where(lifecycle.on_open_deal())
    if f.ceo:
        stmt = stmt.where(is_ceo_sql(P.title))
    if f.needs_data:
        stmt = stmt.where(P.do_not_contact.is_(False), or_(~_has(P.email), ~_has(P.linkedin_url), ~_has(P.title)))
    if f.campaign == "in":
        stmt = stmt.where(lifecycle.in_campaign())
    if f.calls == "never":
        stmt = stmt.where(~lifecycle.ever_called())
    elif f.calls == "not_since_sdr":
        stmt = stmt.where(lifecycle.ever_called(), call_attempts() == 0)
    elif f.calls == "3plus":
        stmt = stmt.where(call_attempts() >= 3)
    if f.meetings_booked:
        stmt = stmt.where(lifecycle.has_meeting())
    if f.emails_opened:
        stmt = stmt.where(P.email_open_count > 0)
    return stmt


def visible(f: ProspectFilters) -> Select:
    # People at Partnerships' own companies stay out of Sales (spec 46.15); Partnerships lists only those (46.4).
    return apply_filters(select(P).outerjoin(A, A.id == P.company_id).where(in_this_workspace(P.company_id, nullable=True)), f)


_partner_rows = table("company_workspace", column("company_id"), column("workspace", String), column("ae_id"), column("sdr_id"))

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
        order = (_search(f.q.strip(), f.exact)[1].asc(), *order)
    owner, sdr = aliased(UserRecord), aliased(UserRecord)
    owner_id, sdr_id = P.assigned_to_id, P.sdr_id
    if workspace.current() == workspace.PARTNER:
        # In Partnerships a person's team is their company's partner AE and SDR (46.4).
        filtered = filtered.outerjoin(_partner_rows, and_(_partner_rows.c.company_id == P.company_id, _partner_rows.c.workspace == workspace.PARTNER))
        owner_id, sdr_id = _partner_rows.c.ae_id, _partner_rows.c.sdr_id
    stmt = (
        filtered.add_columns(A.name, A.domain, A.additional_domains, account_lifecycle.worked_out_status(), owner, sdr, call_attempts(), last_touch(), lifecycle.worked_out_status(), A.lead_origin, A.marketing_channel, A.events)
        .outerjoin(owner, owner.id == owner_id)
        .outerjoin(sdr, sdr.id == sdr_id)
        .order_by(*order)
        .limit(limit)
        .offset(offset)
    )
    return (await session.execute(stmt)).all(), int(total or 0)
