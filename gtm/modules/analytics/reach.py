"""Who did what to whom in a period: calls, emails and LinkedIn per person, and which people they reached and heard back from.

Calls and emails are counted by the rules the reports use (gtm.modules.reports). Responded means a call connected,
someone emailed back (inbox sync stores mail received with no event, so a reply is any synced mail from outside us on a
known person) or wrote back on LinkedIn (a ``reply_received`` touch, R20). A LinkedIn request is Accepted when the rep's
link with the person says so (Watchtower, ``campaign_channels.ACCEPTED``): the one definition the campaign funnel uses too.
Test prospects count for nobody. Nor does anything with people at an account where a deal is being worked or that is already a customer: that is not
outreach to a prospect (``lifecycle.not_outreach_off``, the one condition the Quota and report loaders share).
"""
from __future__ import annotations

import asyncio
import hashlib
import time
import uuid
from types import MappingProxyType
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import lifecycle
from gtm.modules.analytics.campaign_channels import ACCEPTED
from gtm.modules.analytics.journey_tables import accounts, drafts, enrollments, link, people, touches
from gtm.modules.analytics.tables import deals
from gtm.modules.analytics.vocabulary import WON, Stages, geography_of
from gtm.modules.reports import calls as call_rules
from gtm.modules.reports import mail
from gtm.modules.sequences import touch_kinds
from gtm.modules.accounts import touch_owners
from gtm.platform import ownership, workspace
from gtm.platform.domains import is_test_prospect


# Every kind of touch a rep logs or marks sent by hand counts as reaching the person (sequences.touch_kinds). Calls and emails are read from their own records.
_LOGGED = tuple(kind for kind in touch_kinds.kinds() if kind not in ("call", "email"))

@dataclass(frozen=True)
class Event:
    """One call or email behind a count, kept for the person ``load(keep=...)`` names, so a count and the list behind it are one pass."""

    at: datetime
    channel: str  # "call", "email", "email_reply", "email_bounced", "linkedin_connect" or "linkedin_message"
    contact_id: uuid.UUID | None
    deal_id: uuid.UUID | None
    person: str | None = None
    subject: str | None = None
    outcome: str | None = None
    connected: bool = False
    # A LinkedIn connection request the person accepted (the rep's link with them says so).
    accepted: bool = False
    # The activity behind the line, so the list can show its text (what was written): fetched for the lines a list shows, not carried here.
    ref: uuid.UUID | None = None
    # Why it is this rep's, and who owns the account now (the current-owner rule): shown on every activity list.
    why: str = ""
    account_owner: str = ""


@dataclass
class Work:
    calls: int = 0
    connected: int = 0
    # Calls whose outcome is "Left a voicemail": still calls, counted in ``calls`` too.
    voicemails: int = 0
    emails: int = 0
    linkedin: int = 0
    # The same LinkedIn touches split: connection requests sent, and every other LinkedIn message. linkedin == connects + messages.
    connects: int = 0
    messages: int = 0
    # Connection requests the person accepted, by the rep's Watchtower link: part of ``connects``.
    accepted: int = 0
    # Emails of theirs that bounced in the period (a sent draft whose ``bounced_at`` fell in it).
    bounced: int = 0
    reached: set[uuid.UUID] = field(default_factory=set)
    responded: set[uuid.UUID] = field(default_factory=set)
    email_replied: set[uuid.UUID] = field(default_factory=set)
    # Who wrote back on LinkedIn, and whose call connected: the other two parts of ``responded`` (a person can be in more than one).
    linkedin_replied: set[uuid.UUID] = field(default_factory=set)
    called: set[uuid.UUID] = field(default_factory=set)
    events: list[Event] = field(default_factory=list)


@dataclass(frozen=True)
class Person:
    account: uuid.UUID | None
    sdr: uuid.UUID | None
    ae: uuid.UUID | None
    outcome: str | None


@dataclass
class Reach:
    by_rep: dict[uuid.UUID | None, Work]
    people: dict[uuid.UUID, Person]

    def accounts_of(self, contact_ids: set[uuid.UUID]) -> set[uuid.UUID]:
        return {account for contact in contact_ids if (account := self.people[contact].account)}

    def positive(self, contact_ids: set[uuid.UUID]) -> int:
        return sum(self.people[contact].outcome == "replied_positive" for contact in contact_ids)

    def negative(self, contact_ids: set[uuid.UUID]) -> int:
        return sum(self.people[contact].outcome in ("replied_negative", "opted_out") for contact in contact_ids)

    def everyone(self, reps: list[uuid.UUID]) -> Work:
        """The work of these reps, or the whole team's. A person two reps reached counts once."""
        total = Work()
        for rep, work in self.by_rep.items():
            if reps and rep not in reps:
                continue
            total.calls, total.connected = total.calls + work.calls, total.connected + work.connected
            total.emails, total.linkedin, total.accepted = total.emails + work.emails, total.linkedin + work.linkedin, total.accepted + work.accepted
            total.connects, total.messages = total.connects + work.connects, total.messages + work.messages
            total.bounced += work.bounced
            total.email_replied |= work.email_replied
            total.linkedin_replied |= work.linkedin_replied
            total.called |= work.called
            total.reached |= work.reached
            total.responded |= work.responded
        return total


class _Anyone:
    """``load(keep=ANYONE)``: hold the events of every rep, for the team line's lists (each rep's own list is the same pass, so the team's is their sum)."""

    def __eq__(self, other: object) -> bool:
        return True

    __hash__ = None  # type: ignore[assignment]  # never a cache key part: ``_key`` answers None for it, so the team's pass is built for its caller alone and kept by nobody


ANYONE: uuid.UUID = _Anyone()  # type: ignore[assignment]


# One pass per (workspace, period, filters) for a short while, shared by every card that builds from it (Activity, My numbers, Quota, the lists, the funnel), and one run for
# requests that ask while it is being built (20 Nov: a first load repeated the same reads for each card and queued behind itself). A pass is the same for every viewer: who may
# see whose figures is decided by each caller before it reads one. Never a failed pass: an error is raised to its caller and nothing is kept. Figures lag a write by up to CACHE_SECONDS.
CACHE_SECONDS = 30.0
# Memory: a pass is megabytes (Data, 21 Nov: a big rep's keep pass 2.2 MB at 7 days to 15 MB all time, the team's 1.5 to 5.4 MB), the pods have little to spare. So few entries, expired ones freed at
# once, and the large ones never kept: a team pass only up to 90 days, a person's lines (keep) only up to 30, nothing for longer (all time).
_CACHE_MAX = 8
MAX_SHARED_DAYS = 90
MAX_SHARED_KEEP_DAYS = 30
_cache: dict[tuple, tuple[float, "Reach"]] = {}
_inflight: dict[tuple, "asyncio.Future[Reach | None]"] = {}


def _shareable(start: datetime, end: datetime, keep) -> bool:
    days = (end - start).total_seconds() / 86400
    return days <= (MAX_SHARED_KEEP_DAYS if keep is not None else MAX_SHARED_DAYS) + 1


def _purge(now: float) -> None:
    """Free every entry that has expired (on every read and every insert), so nothing old is held until it is bumped out."""
    for key in [k for k, (expires, _) in _cache.items() if expires <= now]:
        _cache.pop(key, None)


def _within_key(within: set[uuid.UUID] | None) -> tuple | None:
    """The visible accounts as a full digest of their sorted ids: two different sets never share a key (a built-in hash() could collide)."""
    if within is None:
        return None
    return (len(within), hashlib.sha256(",".join(sorted(str(item) for item in within)).encode()).hexdigest())


_PLAIN_IDS = (uuid.UUID, str, int)


def _plain(value: object) -> bool:
    return value is None or type(value) in _PLAIN_IDS


def _key(session: AsyncSession, start: datetime, end: datetime, stages: Stages, geographies, keep, within, keep_unassigned) -> tuple | None:
    """The key a pass is shared under, or None when anything asked for is not a plain value (then the pass is built for that caller alone and kept by nobody).

    A key only ever holds a workspace name, datetimes, strings, a person's id and a digest: never an object whose equality or hash is its own (a "matches anyone" stand-in for a person, an unhashable
    set), because such a key would raise on lookup or hand one caller another's pass.
    """
    safe = (
        _plain(keep) and type(keep_unassigned) is bool and type(start) is datetime and type(end) is datetime
        and (geographies is None or (type(geographies) in (set, frozenset, list, tuple) and all(type(g) is str for g in geographies)))
        and (within is None or (type(within) in (set, frozenset) and all(type(item) in (uuid.UUID, str) for item in within)))
    )  # fmt: skip
    if not safe:
        return None
    # The end of a live period is "now", different by microseconds for each card: share the pass within the same half minute.
    shared_end = end.replace(second=(end.second // 30) * 30, microsecond=0)
    return (
        workspace.current(session), start, shared_end, repr(stages), tuple(sorted(geographies)) if geographies else None, keep,
        _within_key(within), keep_unassigned,
    )  # fmt: skip


async def load(
    session: AsyncSession, start: datetime, end: datetime, stages: Stages, geographies: set[str] | None = None, keep: uuid.UUID | None = None, within: set[uuid.UUID] | None = None, keep_unassigned: bool = False,
) -> "Reach":  # fmt: skip
    """The pass ``_load`` makes, shared for ``CACHE_SECONDS`` by everything that asks for the same period and filters (see the note above)."""
    if CACHE_SECONDS <= 0:
        return await _load(session, start, end, stages, geographies, keep, within, keep_unassigned)
    key = _key(session, start, end, stages, geographies, keep, within, keep_unassigned)
    if key is None:  # something that is not a plain value was asked for: no sharing, no key
        return await _load(session, start, end, stages, geographies, keep, within, keep_unassigned)
    if not _shareable(start, end, keep):  # too large to hold: built for this caller alone
        return await _load(session, start, end, stages, geographies, keep, within, keep_unassigned)
    now = time.monotonic()
    _purge(now)
    hit = _cache.get(key)
    if hit and hit[0] > now:
        return hit[1]
    running = _inflight.get(key)
    if running is not None:
        shared = await asyncio.shield(running)
        if shared is not None:  # None: the one that was building it failed or was cancelled, so build it here
            return shared
    future: asyncio.Future[Reach | None] = asyncio.get_running_loop().create_future()
    _inflight[key] = future
    result: Reach | None = None
    try:
        result = await _load(session, start, end, stages, geographies, keep, within, keep_unassigned)
        _purge(time.monotonic())
        while len(_cache) >= _CACHE_MAX:  # room for this one: the one expiring soonest goes
            _cache.pop(min(_cache, key=lambda k: _cache[k][0]), None)
        _cache[key] = (time.monotonic() + CACHE_SECONDS, result)
        return result
    finally:
        _inflight.pop(key, None)
        if not future.done():
            future.set_result(result)


async def _load(
    session: AsyncSession, start: datetime, end: datetime, stages: Stages, geographies: set[str] | None = None, keep: uuid.UUID | None = None, within: set[uuid.UUID] | None = None, keep_unassigned: bool = False,
) -> Reach:  # fmt: skip
    """``keep``: also hold each call and email counted for this person (``Work.events``); ``keep_unassigned``: the same for the touches nobody's number holds (Unassigned), each with who made it.

    ``within``: count only work on people at these accounts (Partnerships' My numbers passes the partner workspace's accounts). None, the Sales default, changes nothing.
    """
    rows = (await session.execute(select(people.c.id, people.c.company_id, people.c.sdr_id, people.c.assigned_to_id, people.c.history_outcome, people.c.email))).all()
    known = {row.id: Person(row.company_id, row.sdr_id, row.assigned_to_id, row.history_outcome) for row in rows if not is_test_prospect(row.email)}
    tested = {row.id for row in rows if row.id not in known}
    deal_rows = (await session.execute(select(deals.c.id, deals.c.stage, deals.c.geography))).all()
    # A call on a deal past the demo is the AE working an opportunity, not prospecting, as the lists behind these numbers say.
    past_demo = {*stages.qualified, WON}
    advanced = {row.id for row in deal_rows if row.stage in past_demo}
    # Work counts where it happened, whoever owns the record.
    region_deals = {row.id for row in deal_rows if geography_of(row.geography) in geographies} if geographies else set()
    region_accounts = {row.id for row in (await session.execute(select(accounts.c.id, accounts.c.region))).all() if geography_of(row.region) in geographies} if geographies else set()

    def counts(contact_id: uuid.UUID | None, deal_id: uuid.UUID | None) -> bool:
        if contact_id in tested:
            return False
        if within is not None and not ((person := known.get(contact_id) if contact_id else None) and person.account in within):
            return False
        if not geographies:
            return True
        person = known.get(contact_id) if contact_id else None
        return deal_id in region_deals or bool(person and person.account in region_accounts)

    by_rep: dict[uuid.UUID | None, Work] = defaultdict(Work)
    owners = await touch_owners.touch_owners(session)
    accepted_links = {(row.contact_id, row.user_id) for row in (await session.execute(select(link.c.contact_id, link.c.user_id).where(link.c.status.in_(ACCEPTED)))).all()}
    for call in await call_rules.load(session, start, end, owners):
        if not counts(call.contact_id, call.deal_id) or call.deal_id in advanced:
            continue
        work = by_rep[call.rep_id]
        work.calls += 1
        work.connected += call.connected
        work.voicemails += bool(call.voicemail)
        if (call.rep_id is not None and call.rep_id == keep) or (call.rep_id is None and keep_unassigned):
            work.events.append(Event(call.at, "call", call.contact_id, call.deal_id, outcome=call.disposition or call.outcome, connected=bool(call.connected), why=_with_doer(call.why, call.rep_id, call.done_by, owners), account_owner=call.account_owner))
        if call.contact_id in known:
            work.reached.add(call.contact_id)
            if call.connected:
                work.responded.add(call.contact_id)
                work.called.add(call.contact_id)

    await _emails(session, start, end, known, by_rep, counts, keep, owners, keep_unassigned)
    await _bounces(session, start, end, known, by_rep, counts, keep, owners, keep_unassigned)

    channel = func.coalesce(func.nullif(func.lower(touches.c.medium), ""), func.lower(touches.c.type))
    logged = await session.execute(
        select(touches.c.id.label("ref"), touches.c.created_at.label("at"), touches.c.created_by_id, touches.c.contact_id, touches.c.deal_id, touches.c.content, touches.c.metadata["event"].astext.label("event"), channel.label("channel"))
        .where(channel.in_(_LOGGED), touches.c.created_at >= start, touches.c.created_at < end, lifecycle.not_outreach_off(touches.c.contact_id, touches.c.deal_id, touches.c.created_at))
    )  # fmt: skip
    for row in logged.all():
        if not counts(row.contact_id, row.deal_id):
            continue
        # An old log with nobody on it is the person's owner's; then only an owner of the account as it is now gets it.
        person = known.get(row.contact_id) if row.contact_id else None
        credit = owners.credit(row.created_by_id or (person.ae or person.sdr if person else None), row.contact_id, row.deal_id)
        if not credit.counts:
            continue
        rep = credit.rep
        work = by_rep[rep]
        if row.channel != "linkedin":
            # Any other kind of touch (WhatsApp, iMessage, a video pitch, whatever comes next) reaches the person too. Its own count is in its own column.
            if row.contact_id in known and touch_kinds.is_ours(row.event):
                work.reached.add(row.contact_id)
            continue
        if row.event == "reply_received":  # what they wrote back (R20): a response, once, and not a touch of ours
            if row.contact_id in known:
                first_reply = row.contact_id not in work.linkedin_replied
                work.reached.add(row.contact_id)
                work.responded.add(row.contact_id)
                work.linkedin_replied.add(row.contact_id)
                # One line per person who wrote back, so the list's length is the LinkedIn replies count.
                if first_reply and ((rep is not None and rep == keep) or (rep is None and keep_unassigned)):
                    work.events.append(Event(row.at, "linkedin_reply", row.contact_id, row.deal_id, subject="Reply", ref=row.ref, why=_with_doer(credit.why, rep, row.created_by_id, owners), account_owner=credit.account_owner))
            continue
        work.linkedin += 1
        connect = row.event == "linkedin_connect"
        work.connects += connect
        work.messages += not connect
        taken = connect and rep is not None and (row.contact_id, rep) in accepted_links
        work.accepted += taken
        if (rep is not None and rep == keep) or (rep is None and keep_unassigned):
            work.events.append(Event(row.at, "linkedin_connect" if connect else "linkedin_message", row.contact_id, row.deal_id, subject="Connection request" if connect else "Message", accepted=taken, ref=row.ref, why=_with_doer(credit.why, rep, row.created_by_id, owners), account_owner=credit.account_owner))
        if row.contact_id in known:
            work.reached.add(row.contact_id)
    return _frozen(Reach(dict(by_rep), known))


def _frozen(reach: Reach) -> Reach:
    """Read-only from here on: the pass is shared between requests, so nothing may change it in place (a sets and lists of a person's work become frozen ones, the maps read-only)."""
    for work in reach.by_rep.values():
        work.reached, work.responded, work.email_replied = frozenset(work.reached), frozenset(work.responded), frozenset(work.email_replied)
        work.linkedin_replied, work.called = frozenset(work.linkedin_replied), frozenset(work.called)
        work.events = tuple(work.events)  # type: ignore[assignment]
    return Reach(MappingProxyType(reach.by_rep), MappingProxyType(reach.people))  # type: ignore[arg-type]


def _with_doer(why: str, rep: uuid.UUID | None, doer: uuid.UUID | None, owners: ownership.TouchOwners) -> str:
    """On an Unassigned touch the reason also says who made it, so someone can fix the account or the person."""
    if rep is not None:
        return why
    return f"{why} · made by {owners.names.get(doer, 'nobody on the team') if doer else 'nobody on the team'}"


async def _emails(session: AsyncSession, start: datetime, end: datetime, known: dict[uuid.UUID, Person], by_rep: dict, counts, keep: uuid.UUID | None, owners: ownership.TouchOwners, keep_unassigned: bool = False) -> None:
    rows = await mail.load_rows(session, start, end)
    if not rows:
        return
    index = await mail.index_of(session)
    seen_ids: dict[str, set[str]] = defaultdict(set)
    reply_line: dict[tuple, int] = {}  # where each person's reply line sits in their rep's events
    seen_manual: set[tuple] = set()
    for row in rows:
        if not counts(row.contact_id, row.deal_id):
            continue
        kind = mail.kind(row)
        if kind == "send" and mail.is_send(row, index):
            sender = mail.send_rep(row, index)
            if mail.first_time(row, sender, seen_ids, seen_manual):
                credit = owners.credit(sender, row.contact_id, row.deal_id)
                if not credit.counts:
                    continue
                rep = credit.rep
                by_rep[rep].emails += 1
                if (rep is not None and rep == keep) or (rep is None and keep_unassigned):
                    by_rep[rep].events.append(Event(row.created_at, "email", row.contact_id, row.deal_id, person=row.email_to, subject=row.email_subject, why=_with_doer(credit.why, rep, sender, owners), account_owner=credit.account_owner))
                if row.contact_id in known:
                    by_rep[rep].reached.add(row.contact_id)
        elif row.contact_id in known and (kind == "reply" or mail.received(row)):
            person = known[row.contact_id]
            credit = owners.credit(mail.reply_rep(row, index) or person.sdr or person.ae, row.contact_id, row.deal_id)
            if not credit.counts:
                continue
            replier = by_rep[credit.rep]
            replier.responded.add(row.contact_id)
            replier.email_replied.add(row.contact_id)
            # One line per person who wrote back, so the list's length is the Replies count, and it is their LATEST counted reply: the rows come oldest first, so a later one takes the line's place.
            if (credit.rep is not None and credit.rep == keep) or (credit.rep is None and keep_unassigned):
                line = Event(row.created_at, "email_reply", row.contact_id, row.deal_id, person=row.email_from, subject=row.email_subject, ref=row.id, why=_with_doer(credit.why, credit.rep, None, owners), account_owner=credit.account_owner)
                slot = (credit.rep, row.contact_id)
                if slot in reply_line:
                    replier.events[reply_line[slot]] = line
                else:
                    reply_line[slot] = len(replier.events)
                    replier.events.append(line)


async def _bounces(session: AsyncSession, start: datetime, end: datetime, known: dict[uuid.UUID, Person], by_rep: dict, counts, keep: uuid.UUID | None, owners: ownership.TouchOwners, keep_unassigned: bool = False) -> None:
    """Campaign emails that bounced in the period, for the rep who sent them: one per email."""
    rows = (await session.execute(
        select(drafts.c.bounced_at, drafts.c.contact_id, drafts.c.subject, enrollments.c.sender_id)
        .join(enrollments, enrollments.c.id == drafts.c.enrollment_id)
        .where(drafts.c.channel == "email", drafts.c.bounced_at >= start, drafts.c.bounced_at < end, lifecycle.not_outreach_off(drafts.c.contact_id, None, drafts.c.bounced_at))
    )).all()  # fmt: skip
    for row in rows:
        if not counts(row.contact_id, None):
            continue
        credit = owners.credit(row.sender_id, row.contact_id, None)
        if not credit.counts:
            continue
        rep = credit.rep
        by_rep[rep].bounced += 1
        if (rep is not None and rep == keep) or (rep is None and keep_unassigned):
            by_rep[rep].events.append(Event(row.bounced_at, "email_bounced", row.contact_id, None, subject=row.subject, why=_with_doer(credit.why, rep, row.sender_id, owners), account_owner=credit.account_owner))
