"""Reads over ``meetings``: who they belong to, where they stand, and who's in the room."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Boolean, Integer, String, Text, and_, column, false, func, or_, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle.closed import BUILT_IN_CLOSED
from gtm.modules.meetings.levels import seniority
from gtm.modules.meetings import work
from gtm.modules.meetings.schemas import MeetingAccount, MeetingAttendee, MeetingDeal, MeetingHidden, MeetingListItem, MeetingPrep
from gtm.platform.domains import is_internal_address
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform import workspace

meetings = table(
    "meetings",
    column("id", UUID), column("title", String), column("company_id", UUID), column("deal_id", UUID), column("scheduled_at"), column("ends_at"), column("time_zone", String),
    column("status", String), column("meeting_type", String), column("pre_brief", Text), column("attendees", JSONB),
    column("raw_notes", Text), column("ai_summary", Text), column("mom_draft", Text), column("meeting_score", Integer),
    column("what_went_right", Text), column("what_went_wrong", Text), column("next_steps", Text), column("created_at"),
    column("updated_at"), column("demo_strategy", Text), column("research_data", JSONB), column("external_source", String),
    column("meeting_url", Text), column("recording_url", Text), column("intel_email_sent_at"), column("owner_user_id", UUID),
    column("synced_by_user_id", UUID), column("synced_at"), column("manually_linked", Boolean), column("is_internal", Boolean),
    column("call_level", String), column("call_level_source", String), column("call_level_set_by_id", UUID), column("call_level_set_at"),
    column("outcome_source", String), column("external_source_id", String), column("workspace", String),
)  # fmt: skip
companies = table(
    "companies", column("id", UUID), column("name", String), column("domain", String), column("assigned_to_id", UUID), column("sdr_id", UUID),
    column("abm_tier", String), column("motion", String),
)  # fmt: skip
deals = workspace.table(
    "deals", column("id", UUID), column("name", String), column("stage", String), column("assigned_to_id", UUID),
    column("sdr_id", UUID), column("deleted_at"),
)  # fmt: skip
contacts = table(
    "contacts", column("id", UUID), column("first_name", String), column("last_name", String), column("title", String),
    column("email", String), column("linkedin_url", String), column("phone", String),
)  # fmt: skip
# What the deal cycle and the fallback prep have written, read without importing either of them.
_cycle = table("deal_cycle_state", column("deal_id", UUID), column("brief", Text), column("highlights", Text), column("brief_at"))
_followed = table("deal_cycle_meetings", column("meeting_id", UUID), column("notes_state", String))
_prepared = table("research_briefs", column("meeting_id", UUID), column("kind", String), column("status", String))
_settings = table("workspace_settings", column("id", Integer), column("internal_domains", JSONB), column("meetings_judged_from"))
_company_cache = table("companies", column("id", UUID), column("enrichment_cache", JSONB))

# The older account research the meeting page folds away, as the enrichment pipeline caches it. Hunter's contacts aren't shown.
ACCOUNT_RESEARCH = ("icp_analysis", "ai_summary", "intent_signals", "competitive_landscape_v2", "google_news")

# A meeting is "in progress" for an hour after it starts; then it needs an outcome
# for two weeks, after which it simply sits in the past.
IN_PROGRESS = timedelta(hours=1)
OUTCOME_WINDOW = timedelta(days=14)
PREVIEW = 4


def base_query():
    return (
        select(
            meetings,
            companies.c.name.label("account_name"), companies.c.domain.label("account_domain"),
            companies.c.assigned_to_id.label("account_ae_id"), companies.c.sdr_id.label("account_sdr_id"),
            deals.c.name.label("deal_name"), deals.c.stage.label("deal_stage"),
            deals.c.assigned_to_id.label("deal_ae_id"), deals.c.sdr_id.label("deal_sdr_id"),
            agent_brief().label("agent_brief"), researched().label("researched"), brief_due().label("brief_due"),
        )
        .outerjoin(companies, companies.c.id == meetings.c.company_id)
        .outerjoin(deals, and_(deals.c.id == meetings.c.deal_id, deals.c.deleted_at.is_(None)))
        .outerjoin(_cycle, _cycle.c.deal_id == deals.c.id)
        .outerjoin(_followed, _followed.c.meeting_id == meetings.c.id)
    )  # fmt: skip


def rep_column():
    return func.coalesce(deals.c.assigned_to_id, companies.c.assigned_to_id, meetings.c.owner_user_id)


def mine(me: uuid.UUID):
    """On your calendar, or on a deal or account you're the AE or SDR for."""
    people = (meetings.c.owner_user_id, meetings.c.synced_by_user_id, deals.c.assigned_to_id, deals.c.sdr_id, companies.c.assigned_to_id, companies.c.sdr_id)
    return or_(*(person == me for person in people))


def is_open():
    """Nothing logged yet: the legacy app stores "scheduled" until an outcome is set."""
    return func.coalesce(meetings.c.status, "scheduled") == "scheduled"


def view_filter(view: str, now: datetime):
    started = meetings.c.scheduled_at < now - IN_PROGRESS
    if view == "upcoming":
        return and_(is_open(), or_(meetings.c.scheduled_at.is_(None), ~started))
    if view == "needs_outcome":
        return and_(is_open(), started, meetings.c.scheduled_at >= now - OUTCOME_WINDOW)
    return or_(~is_open(), started)


def needs_review():
    return and_(meetings.c.is_internal.is_not(True), or_(meetings.c.company_id.is_(None), deals.c.id.is_(None)))


def _filled(col):
    return func.coalesce(func.length(func.trim(col)), 0) > 0


def agent_brief():
    """The Deal Assistant has written the deal's brief since this meeting was booked. A brief from before then was for an earlier meeting."""
    return func.coalesce(and_(or_(_filled(_cycle.c.brief), _filled(_cycle.c.highlights)), _cycle.c.brief_at >= meetings.c.created_at), false())


def researched():
    """The fallback prep has been written for this meeting."""
    p = _prepared.c
    return select(p.meeting_id).where(p.meeting_id == meetings.c.id, p.kind == "meeting", p.status == "ready").exists()


def brief_due():
    """The deal cycle follows this meeting on an open deal, so a brief should come. It leaves customers' meetings, repeats of a series and meetings added by hand alone."""
    return func.coalesce(and_(_followed.c.notes_state != "skipped", deals.c.stage.not_in(BUILT_IN_CLOSED)), false())


def has_prep():
    """The Deal Assistant's brief or the fallback prep. What the older tools wrote doesn't count: none of it had the agents' context."""
    return or_(agent_brief(), researched())


def intel_of(row: Any) -> dict[str, Any] | None:
    """The web-intel run, if research_data holds one. The tl;dv sync stores recording insights there instead."""
    research = row.research_data if isinstance(row.research_data, dict) else None
    return research if research and "tldv" not in research else None


async def judged_from(session: AsyncSession) -> datetime:
    """Meetings from before who-joined was checked keep what they had: it was set once, when the rule shipped. A tool goes back over older ones on request."""
    return await session.scalar(select(_settings.c.meetings_judged_from).where(_settings.c.id == 1)) or datetime.min


async def internal_domains(session: AsyncSession) -> set[str]:
    raw = await session.scalar(select(_settings.c.internal_domains).where(_settings.c.id == 1))
    domains = {str(d).strip().lower().removeprefix("www.") for d in raw or [] if str(d or "").strip()}
    return domains or {"beacon.li"}


async def prospect_lookup(session: AsyncSession, rows: list[Any]) -> dict[str, Any]:
    """Prospects behind attendees, by contact id and by email, to fill in missing titles."""
    ids, emails = set(), set()
    for row in rows:
        for attendee in row.attendees if isinstance(row.attendees, list) else []:
            if not isinstance(attendee, dict):
                continue
            if attendee.get("contact_id"):
                try:
                    ids.add(uuid.UUID(str(attendee["contact_id"])))
                except ValueError:
                    pass
            if attendee.get("email"):
                emails.add(str(attendee["email"]).strip().lower())
    if not ids and not emails:
        return {}
    found = (await session.execute(select(contacts).where(or_(contacts.c.id.in_(list(ids)), func.lower(contacts.c.email).in_(list(emails)))))).all()
    lookup: dict[str, Any] = {}
    for contact in found:
        lookup[str(contact.id)] = contact
        if contact.email:
            lookup.setdefault(contact.email.strip().lower(), contact)
    return lookup


def attendees_of(row: Any, internal: set[str], lookup: dict[str, Any]) -> list[MeetingAttendee]:
    """Everyone on the invite, theirs first, with titles filled in from our prospects."""
    people: list[MeetingAttendee] = []
    for raw in row.attendees if isinstance(row.attendees, list) else []:
        if not isinstance(raw, dict):
            continue
        email = str(raw.get("email") or "").strip() or None
        contact = lookup.get(str(raw.get("contact_id") or "")) or lookup.get((email or "").lower())
        title = raw.get("title") or (contact.title if contact else None)
        name = raw.get("name") or (" ".join(p for p in (contact.first_name, contact.last_name) if p) if contact else None)
        is_internal = is_internal_address(email, internal)
        people.append(MeetingAttendee(
            name=name or None, email=email, title=title or None, internal=is_internal, organizer=raw.get("role") == "organizer",
            seniority=None if is_internal else seniority(title), prospect_id=contact.id if contact else None,
            linkedin_url=raw.get("linkedin_url") or (contact.linkedin_url if contact else None), phone=contact.phone if contact else None,
        ))  # fmt: skip
    return sorted(people, key=lambda a: a.internal)


RANK = {"exec": 0, "vp": 1, "director": 2}


async def people_names(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = [i for i in ids if i]
    if not wanted:
        return {}
    return dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(wanted)))).all())


def person(names: dict[uuid.UUID, str], user_id: uuid.UUID | None) -> PersonRef | None:
    return PersonRef(id=user_id, name=names.get(user_id) or "Former teammate") if user_id else None


def present(text: str | None) -> bool:
    return bool((text or "").strip())


def hidden_of(reason: work.Reason | None, names: dict[uuid.UUID, str]) -> MeetingHidden | None:
    if reason is None:
        return None
    return MeetingHidden(kind=reason.kind, until=reason.until, by=person(names, reason.by_id), at=reason.at, just_this_one=reason.just_this_one)


def to_item(row: Any, attendees: list[MeetingAttendee], names: dict[uuid.UUID, str], reason: work.Reason | None = None) -> MeetingListItem:
    theirs = [a for a in attendees if not a.internal]
    ranked = sorted((a.seniority for a in theirs if a.seniority), key=RANK.__getitem__)
    source = row.external_source or "manual"
    return MeetingListItem(
        id=row.id, title=row.title or "Untitled meeting", scheduled_at=row.scheduled_at, status=row.status or "scheduled",
        type=row.meeting_type, call_level=row.call_level, internal=bool(row.is_internal),
        account=MeetingAccount(id=row.company_id, name=row.account_name, domain=row.account_domain) if row.company_id and row.account_name else None,
        deal=MeetingDeal(id=row.deal_id, name=row.deal_name, stage=row.deal_stage) if row.deal_id and row.deal_name else None,
        rep=person(names, row.deal_ae_id or row.account_ae_id or row.owner_user_id), sdr=person(names, row.deal_sdr_id or row.account_sdr_id),
        attendees_preview=theirs[:PREVIEW], external_count=len(theirs), top_seniority=ranked[0] if ranked else None,
        prep=MeetingPrep(agent_brief=bool(row.agent_brief), researched=bool(row.researched), brief_due=bool(row.brief_due)),
        needs_review=not row.is_internal and not (row.company_id and row.account_name and row.deal_id and row.deal_name),
        # tl;dv stores its recording page in meeting_url, not a link to join.
        join_url=None if source == "tldv" else (row.meeting_url or "").strip() or None, source=source, score=row.meeting_score,
        has_recording=source == "tldv" or present(row.recording_url), hidden=hidden_of(reason, names),
        held_from=row.outcome_source if row.outcome_source in ("recording", "stage_move", "email", "notes", "no_client") else None,
    )  # fmt: skip


async def to_items(session: AsyncSession, rows: list[Any]) -> list[MeetingListItem]:
    internal = await internal_domains(session)
    lookup = await prospect_lookup(session, rows)
    reasons = await work.reasons(session, [row.id for row in rows])
    ids = {i for row in rows for i in (row.deal_ae_id, row.account_ae_id, row.owner_user_id, row.deal_sdr_id, row.account_sdr_id)} | {reason.by_id for reason in reasons.values()}
    names = await people_names(session, ids)
    return [to_item(row, attendees_of(row, internal, lookup), names, reasons.get(row.id)) for row in rows]


async def account_research(session: AsyncSession, company_id: uuid.UUID | None) -> dict[str, Any] | None:
    """The account's cached research, each entry unwrapped from its {data, fetched_at} envelope."""
    if not company_id:
        return None
    cache = await session.scalar(select(_company_cache.c.enrichment_cache).where(_company_cache.c.id == company_id))
    if not isinstance(cache, dict):
        return None
    found = {}
    for key in ACCOUNT_RESEARCH:
        entry = cache.get(key)
        value = entry["data"] if isinstance(entry, dict) and "data" in entry else entry
        if value not in (None, {}, []):
            found[key] = value
    return found or None
