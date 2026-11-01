"""Engagement events for a deal (its own touches, its stakeholders' and its meetings), an account (its prospects',
its live deals' and its meetings) or a prospect (their own touches), and what the latest touches said.

The board reads every live deal's events on each load and every open board reloads on each deal edit, so a
deal's events are kept per API process beside a fingerprint of their rows (how many, and the sum of their row
versions): a touch or meeting added, edited, moved or deleted, or a stakeholder joining or leaving, changes it.
The fingerprint kept is the one of the rows actually read, so a touch committed mid-read can't hide behind it.
A booked meeting's time passing changes nothing in the rows, so a deal is read again once one has.

A deal's meetings are the ones linked to it and, since the calendar links a meeting to a deal only when its
account has one open deal, its account's unlinked meetings that one of its stakeholders is on.

A deal's people are its stakeholders who are the account's own: never a teammate (Beacon's addresses are on deals for
collaboration), and never a contact of another account unless their address is on the account's own domains (a meeting
or thread filed on the wrong deal brings its attendees along as stakeholders, and their own mail then follows them). A touch counts for a deal only if it has no
contact or its contact is one of those people, and a linked meeting only if someone hand-linked it or one of those
people, or anyone on the account's own domains, is on it. What can't be judged stays: a contact or deal with no
account, an account with no real domain, an invite with nobody outside. The fingerprint below still counts every row
read, so the cache is unchanged; it doesn't see a contact moved to another account, which shows at the next touch.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Integer, String, Text, and_, bindparam, column, false, or_, select, table, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.engagement.rules import TOUCH_TYPES, Event, Upcoming, from_activities, from_meetings, merge
from gtm.modules.engagement.text import snippet, topic
from gtm.modules.reports.calls import Dispositions, dispositions
from gtm.platform.domains import is_ours

A = table(
    "activities", column("id", UUID), column("deal_id", UUID), column("contact_id", UUID), column("type", String), column("source", String),
    column("created_at", DateTime), column("created_by_id", UUID), column("email_from", String), column("email_to", Text),
    column("email_cc", Text), column("email_bcc", Text), column("call_id", String), column("call_outcome", String),
    column("call_duration", Integer), column("metadata", JSONB), column("content", Text), column("email_subject", String),
    column("ai_summary", Text), column("medium", String),
)  # fmt: skip
M = table("meetings", column("id", UUID), column("deal_id", UUID), column("company_id", UUID), column("title", String),
          column("scheduled_at", DateTime), column("status", String), column("is_internal"), column("attendees", JSONB),
          column("owner_user_id", UUID), column("external_source", String), column("external_source_id", String), column("manually_linked", Boolean))  # fmt: skip
DC = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID))
C = table("contacts", column("id", UUID), column("company_id", UUID), column("email", String))
D = table("deals", column("id", UUID), column("company_id", UUID), column("deleted_at"))
CO = table("companies", column("id", UUID), column("domain", String), column("additional_domains", JSONB))

# Light columns for classifying: a call's content is read for its disposition, an email's body never is, and of the
# metadata (which can hold whole transcripts) only the keys the rules read.
_META = text("""jsonb_build_object('event_type', activities.metadata->'event_type', 'email_status', activities.metadata->'email_status',
    'direction', activities.metadata->'direction', 'data_direction', activities.metadata->'data'->'direction',
    'call_disposition', activities.metadata->'call_disposition', 'meeting_id', activities.metadata->'meeting_id') AS metadata""")
_LIGHT = (A.c.id, A.c.deal_id, A.c.contact_id, A.c.type, A.c.source, A.c.medium, A.c.created_at, A.c.created_by_id, A.c.email_from,
          A.c.email_to, A.c.email_cc, A.c.email_bcc, A.c.call_id, A.c.call_outcome, A.c.call_duration, _META,
          text("CASE WHEN activities.type = 'call' THEN activities.content END AS content"))  # fmt: skip
_MEETING = (M.c.id, M.c.deal_id, M.c.company_id, M.c.title, M.c.scheduled_at, M.c.status, M.c.is_internal, M.c.attendees, M.c.owner_user_id,
            M.c.external_source, M.c.external_source_id, M.c.manually_linked)  # fmt: skip
# Whose a touch's contact is: read beside the touch, to tell the account's people from a teammate or another account's.
_WHOSE = (C.c.email.label("contact_email"), C.c.company_id.label("contact_company"))
_ROW_VERSION = text("activities.xmin::text::bigint AS v")
_MEETING_VERSION = text("meetings.xmin::text::bigint AS v")
_TOUCHES = A.c.type.in_(TOUCH_TYPES)


@dataclass
class Found:
    """A scope's engagement: its events newest first, the meetings to come, and what its latest touches said."""

    events: list[Event] = field(default_factory=list)
    upcoming: list[Upcoming] = field(default_factory=list)
    said: dict[uuid.UUID, str] = field(default_factory=dict)  # activity or meeting id -> a snippet
    topic: str | None = None  # what the latest touches are about ("Pricing"), on record pages


def _found(rows: list[Any], meetings: list[Any], kinds: Dispositions, now: datetime, emails: dict[str, uuid.UUID] | None = None,
           people: frozenset[uuid.UUID] | None = None) -> Found:  # fmt: skip
    unique = list({row.id: row for row in rows}.values())
    distinct = list({meeting.id: meeting for meeting in meetings}.values())
    held, upcoming = from_meetings(distinct, now, emails, people)
    tldv = frozenset(str(m.external_source_id) for m in distinct if (m.external_source or "") == "tldv" and m.external_source_id)
    titles = {meeting.id: meeting.title or "Meeting" for meeting in meetings}
    found = Found(merge(from_activities(unique, kinds, tldv), held), upcoming)
    found.said = {mid: snippet(title) for mid, title in titles.items()}
    return found


async def _describe(session: AsyncSession, found: dict[Any, Found], *, topics: bool, now: datetime) -> None:
    """Snippets for each scope's latest touch on each side, and on record pages what the latest touches are about: one query for all."""
    wanted: dict[uuid.UUID, None] = {}
    per_scope: dict[Any, dict[str, list[uuid.UUID]]] = {}
    for key, f in found.items():
        sides: dict[str, list[uuid.UUID]] = {"rep": [], "client": []}
        for event in f.events:
            if event.at > now or not event.activity_id or not event.counts:
                continue
            if len(sides[event.side]) < (6 if topics else 1) and event.activity_id not in sides[event.side]:
                sides[event.side].append(event.activity_id)
                wanted[event.activity_id] = None
        per_scope[key] = sides
    if not wanted:
        return
    rows = {row.id: row for row in (await session.execute(
        select(A.c.id, A.c.created_at, A.c.email_subject, A.c.content, A.c.ai_summary, A.c.metadata).where(A.c.id.in_(list(wanted)))
    )).all()}  # fmt: skip
    for key, f in found.items():
        picked = {side: [rows[i] for i in ids if i in rows] for side, ids in per_scope[key].items()}
        for side_rows in picked.values():
            for row in side_rows[:1]:
                f.said[row.id] = next((s for s in (snippet(row.ai_summary), snippet(row.email_subject), snippet(row.content)) if s), "")
        if topics:
            f.topic = topic(picked["client"]) or topic(picked["rep"])


# The board's cache: deal id -> (fingerprint, events, meetings to come, snippets). Each API process keeps its own.
_DEALS: dict[uuid.UUID, tuple[tuple[int, int], Found]] = {}
_FINGERPRINTS = text("""
    SELECT deal_id, count(*) AS n, coalesce(sum(v), 0) AS v FROM (
        SELECT a.deal_id, a.xmin::text::bigint AS v FROM activities a WHERE a.deal_id = ANY(:ids) AND a.type = ANY(:types)
        UNION ALL
        SELECT dc.deal_id, a.xmin::text::bigint FROM deal_contacts dc JOIN activities a ON a.contact_id = dc.contact_id
        WHERE dc.deal_id = ANY(:ids) AND a.type = ANY(:types)
        UNION ALL
        SELECT m.deal_id, m.xmin::text::bigint FROM meetings m WHERE m.deal_id = ANY(:ids)
        UNION ALL
        SELECT d.id, m.xmin::text::bigint FROM deals d JOIN meetings m ON m.company_id = d.company_id AND m.deal_id IS NULL
        WHERE d.id = ANY(:ids)
    ) touches GROUP BY deal_id
""").bindparams(bindparam("ids", type_=ARRAY(UUID(as_uuid=True))), bindparam("types", type_=ARRAY(String)))  # fmt: skip


def _passed(found: Found, now: datetime) -> bool:
    return any(meeting.at < now for meeting in found.upcoming)


async def deals(session: AsyncSession, deal_ids: list[uuid.UUID], now: datetime) -> dict[uuid.UUID, Found]:
    """Every listed deal's engagement, reading again only deals whose touches or meetings changed."""
    if not deal_ids:
        return {}
    prints = {row.deal_id: (int(row.n), int(row.v)) for row in await session.execute(_FINGERPRINTS, {"ids": deal_ids, "types": list(TOUCH_TYPES)})}
    stale = [d for d in deal_ids if (kept := _DEALS.get(d)) is None or kept[0] != prints.get(d, (0, 0)) or _passed(kept[1], now)]
    if stale:
        fresh, read = await _deal_scopes(session, stale, now)
        await _describe(session, fresh, topics=False, now=now)
        for deal_id in stale:
            _DEALS[deal_id] = (read[deal_id], fresh[deal_id])
    return {deal_id: _DEALS[deal_id][1] for deal_id in deal_ids}


def _attends(meeting: Any, people: set[uuid.UUID], emails: dict[str, uuid.UUID]) -> bool:
    for attendee in meeting.attendees if isinstance(meeting.attendees, list) else []:
        if not isinstance(attendee, dict):
            continue
        if str(attendee.get("contact_id") or "") in {str(p) for p in people} or str(attendee.get("email") or "").strip().lower() in emails:
            return True
    return False


def _belongs(email: str | None, company_id: uuid.UUID | None, deal_company: uuid.UUID | None, domains: set[str]) -> bool:
    """Whether a contact can be a deal's person: not a teammate's address, not another account's. Nobody is ruled out for
    want of an account, theirs or the deal's, and an address on the account's own domains is its person wherever the
    contact record was filed (Alight's VP on an alight.com address sits under Strada)."""
    if email and is_ours(email):
        return False
    if deal_company is None or company_id is None or company_id == deal_company:
        return True
    return bool(email) and _on_domains(email.strip().lower(), domains)


def _counts_for(row: Any, deal_company: uuid.UUID | None, domains: set[str], refused: set[str]) -> bool:
    """Whether a touch read for a deal is the account's: its contact (if any) is one of the account's people, and it isn't
    tl;dv's own record of a meeting the deal doesn't count (that meeting would otherwise come back as a touch)."""
    if row.contact_id is not None and not _belongs(row.contact_email, row.contact_company, deal_company, domains):
        return False
    meta = row.metadata if isinstance(row.metadata, dict) else {}
    return not ((row.source or "").lower() == "tldv" and str(meta.get("meeting_id") or "") in refused)


def _domains(domain: Any, aliases: Any) -> set[str]:
    """An account's real web domains: its own and its other ones; none for the placeholder an unresolved account carries."""
    found = {str(d).strip().lower().removeprefix("www.") for d in (domain, *(aliases if isinstance(aliases, list) else [])) if d}
    return {d for d in found if d and not d.endswith(UNRESOLVED_DOMAIN_SUFFIX)}


def _on_domains(address: str, domains: set[str]) -> bool:
    host = address.rsplit("@", 1)[-1]
    return host in domains or any(host.endswith(f".{d}") for d in domains)


def _its_own(meeting: Any, people: set[uuid.UUID], emails: dict[str, uuid.UUID], domains: set[str]) -> bool:
    """Whether a meeting linked to a deal is with that deal's account. Linking auto-follows a stakeholder, and a stakeholder
    can be the wrong one (a teammate, another account's contact), so a link counts when someone hand-linked it, or one of
    the deal's people or anyone on the account's domains is on it. When nothing can be told, it counts."""
    if meeting.manually_linked or not domains:
        return True
    outside, ids = False, {str(p) for p in people}
    for attendee in meeting.attendees if isinstance(meeting.attendees, list) else []:
        if not isinstance(attendee, dict):
            continue
        email = str(attendee.get("email") or "").strip().lower()
        if str(attendee.get("contact_id") or "") in ids:
            return True
        if email and "@" in email and not is_ours(email):
            outside = True
            if email in emails or _on_domains(email, domains):
                return True
    return not outside


async def _deal_scopes(session: AsyncSession, deal_ids: list[uuid.UUID], now: datetime) -> tuple[dict[uuid.UUID, Found], dict[uuid.UUID, tuple[int, int]]]:
    """Each deal's engagement, and the fingerprint of the rows read for it (the same rows ``_FINGERPRINTS`` counts)."""
    kinds = await dispositions(session)
    direct = (select(A.c.deal_id.label("scope"), *_LIGHT, _ROW_VERSION, *_WHOSE).select_from(A.outerjoin(C, C.c.id == A.c.contact_id))
              .where(A.c.deal_id.in_(deal_ids), _TOUCHES))  # fmt: skip
    via = (select(DC.c.deal_id.label("scope"), *_LIGHT, _ROW_VERSION, *_WHOSE).select_from(DC.join(A, A.c.contact_id == DC.c.contact_id).join(C, C.c.id == A.c.contact_id))
           .where(DC.c.deal_id.in_(deal_ids), _TOUCHES))  # fmt: skip
    rows: dict[uuid.UUID, list[Any]] = {deal_id: [] for deal_id in deal_ids}
    read = {deal_id: [0, 0] for deal_id in deal_ids}
    for query in (direct, via):
        for row in (await session.execute(query)).all():
            rows[row.scope].append(row)
            read[row.scope][0] += 1
            read[row.scope][1] += int(row.v)
    company_of: dict[uuid.UUID, uuid.UUID | None] = {}
    by_company: dict[uuid.UUID, list[uuid.UUID]] = {}
    for deal_id, company_id in (await session.execute(select(D.c.id, D.c.company_id).where(D.c.id.in_(deal_ids)))).all():
        company_of[deal_id] = company_id
        if company_id:
            by_company.setdefault(company_id, []).append(deal_id)
    domains: dict[uuid.UUID, set[str]] = {deal_id: set() for deal_id in deal_ids}
    if by_company:
        for company_id, domain, aliases in (await session.execute(select(CO.c.id, CO.c.domain, CO.c.additional_domains).where(CO.c.id.in_(list(by_company))))).all():
            for deal_id in by_company[company_id]:
                domains[deal_id] = _domains(domain, aliases)
    people: dict[uuid.UUID, set[uuid.UUID]] = {deal_id: set() for deal_id in deal_ids}
    emails: dict[uuid.UUID, dict[str, uuid.UUID]] = {deal_id: {} for deal_id in deal_ids}
    for row in (await session.execute(select(DC.c.deal_id, C.c.id, C.c.email, C.c.company_id).join(C, C.c.id == DC.c.contact_id).where(DC.c.deal_id.in_(deal_ids)))).all():
        if not _belongs(row.email, row.company_id, company_of.get(row.deal_id), domains[row.deal_id]):
            continue
        people[row.deal_id].add(row.id)
        if row.email:
            emails[row.deal_id][row.email.strip().lower()] = row.id
    unlinked = and_(M.c.deal_id.is_(None), M.c.company_id.in_(list(by_company))) if by_company else false()
    meetings: dict[uuid.UUID, list[Any]] = {deal_id: [] for deal_id in deal_ids}
    refused: dict[uuid.UUID, set[str]] = {deal_id: set() for deal_id in deal_ids}  # tl;dv ids of the linked meetings that aren't the account's
    for meeting in (await session.execute(select(*_MEETING, _MEETING_VERSION).where(or_(M.c.deal_id.in_(deal_ids), unlinked)))).all():
        owners = [meeting.deal_id] if meeting.deal_id else by_company.get(meeting.company_id, [])
        for deal_id in owners:
            read[deal_id][0] += 1
            read[deal_id][1] += int(meeting.v)
            counts = _its_own(meeting, people[deal_id], emails[deal_id], domains[deal_id]) if meeting.deal_id else _attends(meeting, people[deal_id], emails[deal_id])
            if counts:
                meetings[deal_id].append(meeting)
            elif meeting.external_source_id and (meeting.external_source or "") == "tldv":
                refused[deal_id].add(str(meeting.external_source_id))
    for deal_id in deal_ids:
        rows[deal_id] = [row for row in rows[deal_id] if _counts_for(row, company_of.get(deal_id), domains[deal_id], refused[deal_id])]
    found = {deal_id: _found(rows[deal_id], meetings[deal_id], kinds, now, emails[deal_id], frozenset(people[deal_id])) for deal_id in deal_ids}
    return found, {deal_id: (n, v) for deal_id, (n, v) in read.items()}


async def deal(session: AsyncSession, deal_id: uuid.UUID, now: datetime) -> Found:
    found = (await _deal_scopes(session, [deal_id], now))[0][deal_id]
    await _describe(session, {deal_id: found}, topics=True, now=now)
    return found


async def account(session: AsyncSession, account_id: uuid.UUID, now: datetime) -> Found:
    people = select(C.c.id).where(C.c.company_id == account_id)
    live = select(D.c.id).where(D.c.company_id == account_id, D.c.deleted_at.is_(None))
    rows = (await session.execute(select(*_LIGHT).where(_TOUCHES, or_(A.c.contact_id.in_(people), A.c.deal_id.in_(live))))).all()
    meetings = (await session.execute(select(*_MEETING).where(or_(M.c.company_id == account_id, M.c.deal_id.in_(live))))).all()
    emails = {row.email.strip().lower(): row.id for row in (await session.execute(select(C.c.id, C.c.email).where(C.c.company_id == account_id, C.c.email.is_not(None)))).all()}
    found = _found(list(rows), list(meetings), await dispositions(session), now, emails)
    await _describe(session, {account_id: found}, topics=True, now=now)
    return found


async def prospect(session: AsyncSession, prospect_id: uuid.UUID, now: datetime) -> Found:
    """Their own touches, and the meetings they're on (by the calendar's match, or their email)."""
    rows = (await session.execute(select(*_LIGHT).where(_TOUCHES, A.c.contact_id == prospect_id))).all()
    email = (await session.scalar(select(C.c.email).where(C.c.id == prospect_id)) or "").strip()
    attending = [M.c.attendees.contains([{"contact_id": str(prospect_id)}])]
    attending += [M.c.attendees.contains([{"email": spelling}]) for spelling in {email, email.lower()} if spelling]
    meetings = (await session.execute(select(*_MEETING).where(or_(*attending)))).all()
    found = _found(list(rows), list(meetings), await dispositions(session), now, {email.lower(): prospect_id} if email else None)
    await _describe(session, {prospect_id: found}, topics=True, now=now)
    return found
