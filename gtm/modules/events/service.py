"""Settings → Events: the list of events and the matches a person looks at."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import checklist, sweeps
from gtm.modules.events import vocabulary as v
from gtm.modules.events.models import EventParticipationRecord, EventRecord
from gtm.modules.events.schemas import EventChange, EventCreate, EventRow
from gtm.modules.intent.models import IntentWatchRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

_p = EventParticipationRecord


def _clean(value: str | None) -> str | None:
    return (value or "").strip() or None


def _website(value: str | None) -> str | None:
    cleaned = _clean(value)
    if cleaned and not cleaned.lower().startswith(("http://", "https://")):
        cleaned = f"https://{cleaned}"
    return cleaned


async def _check_people(session: AsyncSession, ids: list[uuid.UUID]) -> None:
    found = set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_(ids), UserRecord.is_active.is_(True)))).all()) if ids else set()
    if set(ids) - found:
        raise Unprocessable("Everyone going must be an active teammate.")


def _check_dates(start: date | None, end: date | None) -> None:
    if start and end and end < start:
        raise Unprocessable("An event can't end before it starts.")


async def list_events(session: AsyncSession) -> list[EventRow]:
    rows = list((await session.scalars(select(EventRecord).order_by(EventRecord.date_start.is_(None), EventRecord.date_start, func.lower(EventRecord.name)))).all())
    counts = {
        row.event_id: (row.confirmed, row.unconfirmed)
        for row in (await session.execute(
            select(_p.event_id, func.count(case((_p.confirmed.is_(True), 1))).label("confirmed"), func.count(case((_p.confirmed.is_(False), 1))).label("unconfirmed")).where(_p.rejected.is_(False)).group_by(_p.event_id)
        )).all()
    }  # fmt: skip
    from gtm.modules.events.models import EventChecklistItemRecord as _i

    prog = {r.event_id: (r.done, r.total) for r in (await session.execute(select(_i.event_id, func.count(case((_i.status.in_(("done", "covered_by_package")), 1))).label("done"), func.count().label("total")).group_by(_i.event_id))).all()}
    person_ids = {person for row in rows for person in (row.beacon_people or [])} | {row.owner_id for row in rows if row.owner_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(person_ids)))).tuples().all()) if person_ids else {}
    run_ids = {row.last_run_id for row in rows if row.last_run_id}
    runs = {run.id: run for run in (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.id.in_(run_ids)))).all()} if run_ids else {}
    found = []
    for row in rows:
        run = runs.get(row.last_run_id) if row.last_run_id else None
        confirmed, unconfirmed = counts.get(row.id, (0, 0))
        found.append(EventRow(
            id=row.id, name=row.name, website=row.website, location=row.location, date_start=row.date_start, date_end=row.date_end, edition_year=row.edition_year, beacon_attending=row.beacon_attending,
            beacon_people=[PersonRef(id=person, name=names.get(person, "Someone")) for person in (row.beacon_people or [])], notes=row.notes, last_swept_at=row.last_swept_at, last_run_status=run.status if run else None,
            last_run_error=run.error if run else None, sweeping=bool(run and run.status in ACTIVE_RUN_STATES), confirmed_count=confirmed, unconfirmed_count=unconfirmed,
            progress_done=prog.get(row.id, (0, 0))[0], progress_total=prog.get(row.id, (0, 0))[1], type=row.type, status=row.status, organiser=row.organiser, format=row.format, city=row.city, booth_options=row.booth_options, stand=row.stand, pass_offer=row.pass_offer, expected_cost_cents=row.expected_cost_cents, currency=row.currency,
            owner=PersonRef(id=row.owner_id, name=names.get(row.owner_id, "Someone")) if row.owner_id else None,
        ))  # fmt: skip
    return found


async def _commit_or_taken(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise Conflict("There's already an event with that name and year.") from None


async def create(session: AsyncSession, actor_id: uuid.UUID, body: EventCreate, now: datetime, *, sweep: bool = True) -> EventRecord:
    """Add an event. If Studio's slot is ready (and ``sweep``: only people who set up sourcing start Studio runs), its sweep (this edition and the two before) starts within a minute."""
    _check_dates(body.date_start, body.date_end)
    await _check_people(session, body.beacon_people)
    if body.owner_id:
        await _check_people(session, [body.owner_id])
    event = EventRecord(
        id=uuid.uuid4(), name=body.name.strip(), website=_website(body.website), location=_clean(body.location), date_start=body.date_start, date_end=body.date_end, edition_year=body.edition_year or (body.date_start.year if body.date_start else None),
        beacon_attending=body.beacon_attending, beacon_people=body.beacon_people, notes=_clean(body.notes), pre_alerts_sent=[], created_by_id=actor_id, created_at=now, updated_at=now,
        type=body.type, status=v.STATUSES[0], organiser=_clean(body.organiser), format=_clean(body.format), city=_clean(body.city), booth_options=body.booth_options, expected_cost_cents=body.expected_cost_cents, currency=body.currency.upper(), owner_id=body.owner_id or actor_id,
    )  # fmt: skip
    session.add(event)
    await _commit_or_taken(session)
    if sweep and await sweeps.usable_slot(session) is not None:
        await sweeps.queue_sweep(session, event, now, started_by=actor_id)
        await session.commit()
    return event


async def _event(session: AsyncSession, event_id: uuid.UUID) -> EventRecord:
    event = await session.get(EventRecord, event_id)
    if event is None:
        raise NotFound("That event doesn't exist.")
    return event


async def change(session: AsyncSession, event_id: uuid.UUID, body: EventChange, now: datetime) -> None:
    event = await _event(session, event_id)
    updates: dict[str, Any] = body.model_dump(exclude_unset=True)
    if "name" in updates:
        if not (updates["name"] or "").strip():
            raise Unprocessable("An event needs a name.")
        updates["name"] = updates["name"].strip()
    if "website" in updates:
        updates["website"] = _website(updates["website"])
    for key in ("location", "notes", "organiser", "city", "format", "stand", "pass_offer"):
        if key in updates:
            updates[key] = _clean(updates[key])
    for key in ("beacon_attending", "beacon_people", "type", "currency"):
        if key in updates and updates[key] is None:
            del updates[key]
    if updates.get("currency"):
        updates["currency"] = updates["currency"].upper()
    if updates.get("owner_id"):
        await _check_people(session, [updates["owner_id"]])
    if updates.get("beacon_people"):
        await _check_people(session, updates["beacon_people"])
    _check_dates(updates.get("date_start", event.date_start), updates.get("date_end", event.date_end))
    # A moved date is a new countdown, so the alerts go again.
    if "date_start" in updates and updates["date_start"] != event.date_start:
        event.pre_alerts_sent = []
        if "edition_year" not in updates and updates["date_start"]:
            updates["edition_year"] = updates["date_start"].year
    old_start = event.date_start
    for key, value in updates.items():
        setattr(event, key, value)
    event.updated_at = now
    if "date_start" in updates and event.date_start != old_start:
        await checklist.recompute_dues(session, event, old_start, now)
    await _commit_or_taken(session)


async def delete(session: AsyncSession, event_id: uuid.UUID) -> None:
    await session.delete(await _event(session, event_id))
    await session.commit()


async def sweep_now(session: AsyncSession, actor_id: uuid.UUID, event_id: uuid.UUID, now: datetime) -> StudioRunRecord:
    run = await sweeps.queue_sweep(session, await _event(session, event_id), now, started_by=actor_id)
    await session.commit()
    return run


async def save_settings(session: AsyncSession, actor_id: uuid.UUID, weekly_enabled: bool, now: datetime) -> None:
    row = await load_settings(session)
    row.event_sweeps = {**sweeps.settings_of(row), "weekly_enabled": weekly_enabled}
    row.updated_by_id, row.updated_at = actor_id, now
    await session.commit()


async def _participation(session: AsyncSession, participation_id: uuid.UUID) -> EventParticipationRecord:
    found = await session.get(_p, participation_id)
    if found is None:
        raise NotFound("That match doesn't exist.")
    return found


async def confirm(session: AsyncSession, participation_id: uuid.UUID, now: datetime) -> None:
    """A person says the short-name match is right, so it counts from now on, as if it had just been found."""
    found = await _participation(session, participation_id)
    if found.confirmed or found.rejected:
        return
    found.confirmed = True
    event = await _event(session, found.event_id)
    watch = await session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.company_id == found.company_id))
    sweeps.announce(session, event, found.role, found.edition_year, found.source_url, watch, now.date(), now)
    await session.commit()


async def reject(session: AsyncSession, participation_id: uuid.UUID) -> None:
    """Not this company. The row stays, so the next sweep doesn't bring it back."""
    found = await _participation(session, participation_id)
    found.rejected, found.confirmed = True, False
    await session.commit()
