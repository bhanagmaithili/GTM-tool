"""What participation is used for (spec 16.3): the intent payload, the Account page and the pre-event alert."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.events.models import EventParticipationRecord, EventRecord
from gtm.modules.events.schemas import AccountEvent, EventContact, Participant
from gtm.modules.intent.models import IntentWatchRecord
from gtm.modules.intent.people import key_people
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

_p = EventParticipationRecord
_e = EventRecord
# How many days before an event its attendees hear, furthest first.
ALERT_DAYS = (14, 3)
_EVENTS_PER_ITEM = 10
ROLE_LABELS = {"sponsor": "Sponsor", "exhibitor": "Exhibitor", "speaker": "Speaker", "attendee_company": "Attending", "partner": "Partner"}


async def for_companies(session: AsyncSession, company_ids: set[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """Each company's events, as Studio is told (spec 15.6), newest first. Unconfirmed matches stay out until someone confirms them."""
    rows = (await session.execute(
        select(_p, _e.name, _e.beacon_attending).join(_e, _e.id == _p.event_id)
        .where(_p.company_id.in_(company_ids), _p.confirmed.is_(True), _p.rejected.is_(False)).order_by(_p.edition_year.desc(), _e.name)
    )).all()  # fmt: skip
    found: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for participation, name, attending in rows:
        items = found.setdefault(participation.company_id, [])
        if len(items) < _EVENTS_PER_ITEM:
            items.append({"event": name, "edition_year": participation.edition_year, "role": participation.role, "event_date": participation.event_date, "source_url": participation.source_url, "beacon_attending": attending})
    return found


async def for_account(session: AsyncSession, company_id: uuid.UUID, today: date) -> list[AccountEvent]:
    """The Account page's Events panel: what's coming up first, then the past, newest first."""
    rows = (await session.execute(
        select(_p, _e).join(_e, _e.id == _p.event_id).where(_p.company_id == company_id, _p.rejected.is_(False)).order_by(_p.edition_year.desc(), _e.name)
    )).all()  # fmt: skip
    items = []
    for participation, event in rows:
        current = participation.edition_year == edition_of(event, today)
        upcoming = current and event.date_start is not None and (event.date_end or event.date_start) >= today
        items.append(AccountEvent(
            id=participation.id, event_id=event.id, event=event.name, edition_year=participation.edition_year, role=participation.role, event_date=participation.event_date or (event.date_start.isoformat() if current and event.date_start else None),
            location=event.location if current else None, source_url=participation.source_url, confirmed=participation.confirmed, beacon_attending=event.beacon_attending and upcoming, upcoming=upcoming,
        ))  # fmt: skip
    return sorted(items, key=lambda item: 0 if item.upcoming else 1)


def edition_of(event: EventRecord, today: date) -> int:
    """The edition an event row is about: what it says, or the year of its date, or this year."""
    return event.edition_year or (event.date_start.year if event.date_start else today.year)


async def participants(session: AsyncSession, event_id: uuid.UUID) -> list[Participant]:
    """Who's taking part, newest edition first: their role, segment and owner, and the people we know there."""
    rows = (await session.execute(
        select(_p, AccountRecord.name, AccountRecord.domain, AccountRecord.assigned_to_id).join(AccountRecord, AccountRecord.id == _p.company_id)
        .where(_p.event_id == event_id, _p.rejected.is_(False), AccountRecord.deleted_at.is_(None)).order_by(_p.edition_year.desc(), AccountRecord.name, _p.role)
    )).all()  # fmt: skip
    company_ids = {row[0].company_id for row in rows}
    if not company_ids:
        return []
    watched = {watch.company_id: watch for watch in (await session.scalars(select(IntentWatchRecord).where(IntentWatchRecord.company_id.in_(company_ids)))).all()}
    deal_ids = {watch.deal_id for watch in watched.values() if watch.deal_id}
    deal_owners = dict((await session.execute(select(DealRecord.id, DealRecord.assigned_to_id).where(DealRecord.id.in_(deal_ids)))).tuples().all()) if deal_ids else {}

    def owner_of(company_id: uuid.UUID, account_owner: uuid.UUID | None) -> uuid.UUID | None:
        watch = watched.get(company_id)
        return (deal_owners.get(watch.deal_id) if watch and watch.deal_id else None) or account_owner

    owner_ids = {owner_of(row[0].company_id, row[3]) for row in rows} - {None}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(owner_ids)))).tuples().all()) if owner_ids else {}
    people = await key_people(session, company_ids)
    found = []
    for participation, company_name, domain, account_owner in rows:
        owner = owner_of(participation.company_id, account_owner)
        watch = watched.get(participation.company_id)
        found.append(Participant(
            id=participation.id, company_id=participation.company_id, company_name=company_name, domain=domain, deal_id=(watch.deal_id if watch else None) or participation.deal_id, edition_year=participation.edition_year, role=participation.role,
            event_date=participation.event_date, source_url=participation.source_url, matched_on=participation.matched_on, matched_text=participation.matched_text, confirmed=participation.confirmed, segment=watch.segment if watch else None,
            owner=PersonRef(id=owner, name=names.get(owner, "Someone")) if owner else None, contacts=[EventContact(name=person.name, title=person.title, linkedin_url=person.linkedin_url) for person in people.get(participation.company_id, [])],
        ))  # fmt: skip
    return found


@dataclass
class PreEventAlert:
    event: EventRecord
    days: int
    recipients: list[uuid.UUID]
    companies: list[str]
    # One line per watched company: its role, segment and owner, and who we know there.
    lines: list[str]


def _line(person: Participant) -> str:
    head = ", ".join(part for part in (ROLE_LABELS.get(person.role, person.role), (person.segment or "").capitalize(), f"owner {person.owner.name}" if person.owner else "no owner") if part)
    known = "; ".join(f"{contact.name} ({contact.title})" if contact.title else contact.name for contact in person.contacts)
    return f"{person.company_name}: {head}" + (f". We know {known}" if known else "")


def alert_due(event: EventRecord, today: date) -> int | None:
    """Which alert is owed, if any. Added late, an event gets just the nearest one."""
    if not event.beacon_attending or event.date_start is None:
        return None
    left = (event.date_start - today).days
    if left < 0:
        return None
    sent = set(event.pre_alerts_sent or [])
    return next((days for days in reversed(ALERT_DAYS) if left <= days and days not in sent), None)


async def due_alerts(session: AsyncSession, today: date) -> list[PreEventAlert]:
    """Events whose attendees are owed a list. Marking them sent is ``mark_sent``, once the alert has gone."""
    events = (await session.scalars(select(_e).where(_e.beacon_attending.is_(True), _e.date_start.is_not(None), _e.date_start >= today))).all()
    found = []
    for event in events:
        days = alert_due(event, today)
        if days is None:
            continue
        # Studio's still looking: the list is about to be better than it is now.
        if event.last_run_id and await session.scalar(select(StudioRunRecord.status).where(StudioRunRecord.id == event.last_run_id)) in ACTIVE_RUN_STATES:
            continue
        taking_part = await participants(session, event.id)
        edition = edition_of(event, today)
        watched = [person for person in taking_part if person.confirmed and person.edition_year == edition and person.segment]
        companies = sorted({person.company_name for person in watched})
        found.append(PreEventAlert(event, days, list(event.beacon_people or []), companies, [_line(person) for person in watched]))
    return found


def mark_sent(event: EventRecord, days: int) -> None:
    """A nearer alert covers any further one not yet sent."""
    event.pre_alerts_sent = sorted({*(event.pre_alerts_sent or []), *(owed for owed in ALERT_DAYS if owed >= days)})
