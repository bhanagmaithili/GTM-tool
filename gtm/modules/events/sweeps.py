"""The participation sweep (spec 16 and 16.2): one Studio run per event, started by the tick like any other run.

Studio matches companies to the watchlist; the CRM ties each match to a company and decides whether it can be trusted.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.accounts.repo import find_by_domains
from gtm.modules.deals.models import DealRecord
from gtm.modules.events import audit_call, proposed_auto
from gtm.modules.events.brief import ROLE_LABELS, edition_of
from gtm.modules.events.models import EventParticipationRecord, EventRecord
from gtm.modules.intent.models import IntentSignalRecord, IntentWatchRecord
from gtm.modules.sourcing.models import SourcingSettingsRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.names import normalize_name, root_domain
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform.errors import Conflict
from gtm.platform.types import utc_now_naive

SLOT = "events.participation"
ROLES = frozenset({"sponsor", "exhibitor", "speaker", "attendee_company", "partner"})
# A name this short matches too much by chance, so a person looks first (spec 16.2).
SHORT_NAME_LETTERS = 4
SWEEP_EVERY = timedelta(days=7)
UPCOMING_WITHIN = timedelta(days=120)
DEFAULT_SWEEPS: dict[str, Any] = {"weekly_enabled": False}


def settings_of(row: SourcingSettingsRecord) -> dict[str, Any]:
    return {**DEFAULT_SWEEPS, **(row.event_sweeps or {})}


async def usable_slot(session: AsyncSession) -> StudioJobSlotRecord | None:
    slot = await session.get(StudioJobSlotRecord, SLOT)
    return slot if slot is not None and slot.ready else None


async def is_sweeping(session: AsyncSession, event: EventRecord) -> bool:
    if event.last_run_id is None:
        return False
    return await session.scalar(select(StudioRunRecord.status).where(StudioRunRecord.id == event.last_run_id)) in ACTIVE_RUN_STATES


async def queue_sweep(session: AsyncSession, event: EventRecord, now: datetime, *, started_by: uuid.UUID | None = None) -> StudioRunRecord:
    """Put a sweep in line for the tick. The caller commits."""
    slot = await usable_slot(session)
    if slot is None:
        raise Conflict(f"The {SLOT} slot is switched off or has no webhook.")
    if await is_sweeping(session, event):
        raise Conflict("A sweep for this event is already going.")
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=SLOT, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=started_by, queued_at=now, counts={}, skipped=[], request={"event_id": str(event.id)})
    session.add(run)
    await session.flush()
    event.last_run_id, event.last_swept_at = run.id, now
    return run


async def plan_due(session: AsyncSession, now: datetime, *, allowed: bool) -> int:
    """The weekly sweep, for events in the next 120 days. Off until someone turns it on, and only where schedules fire."""
    if not allowed or not settings_of(await load_settings(session))["weekly_enabled"] or await usable_slot(session) is None:
        await session.commit()
        return 0
    today = now.date()
    due = (await session.scalars(
        select(EventRecord).where(
            or_(
                and_(EventRecord.date_start >= today, EventRecord.date_start <= today + UPCOMING_WITHIN),
                and_(EventRecord.status == "Proposed", or_(EventRecord.date_start.is_(None), EventRecord.website.is_(None), EventRecord.website == "")),  # the sweep is how a Proposed event gets them
            ),
            or_(EventRecord.last_swept_at.is_(None), EventRecord.last_swept_at <= now - SWEEP_EVERY),
        )
    )).all()  # fmt: skip
    queued = 0
    for event in due:
        if await is_sweeping(session, event):
            continue
        await queue_sweep(session, event, now)
        queued += 1
    await session.commit()
    return queued


async def build_payload(session: AsyncSession, run: StudioRunRecord, today: date) -> dict[str, Any]:
    """Studio's input: nested objects go as JSON strings, because its templates read top-level values."""
    event = await session.get(EventRecord, uuid.UUID(str((run.request or {}).get("event_id"))))
    if event is None:
        raise StudioError("That event was deleted before its sweep started.")
    watch = (await session.scalars(select(IntentWatchRecord).order_by(IntentWatchRecord.domain))).all()
    return {
        "events": json.dumps([{"name": event.name, "website": event.website, "year": edition_of(event, today), "date": event.date_start.isoformat() if event.date_start else None}]),
        "data": json.dumps({"watch": [{"company": row.company_name, "domain": row.domain, "deal_id": str(row.deal_id) if row.deal_id else None, "segment": row.segment} for row in watch]}),
    }


def is_short_name(name: object) -> bool:
    return len(re.sub(r"[^a-z]", "", normalize_name(name))) <= SHORT_NAME_LETTERS


def announce(session: AsyncSession, event: EventRecord, role: str, edition_year: int, source_url: str | None, watch: IntentWatchRecord | None, today: date, now: datetime) -> bool:
    """A new, trusted participation for an upcoming event goes to the next check, and makes it due within a day (spec 16.3)."""
    upcoming = event.date_start is not None and event.date_start >= today and edition_year == edition_of(event, today)
    if watch is None or not upcoming:
        return False
    session.add(IntentSignalRecord(
        domain=watch.domain, deal_id=watch.deal_id, sourcing_account_id=watch.sourcing_account_id, company_id=watch.company_id, source="events", polarity="positive", type=role, detail=f"{ROLE_LABELS.get(role, role)} at {event.name} {edition_year}",
        date=event.date_start.isoformat(), source_url=source_url, strength="medium", is_trigger=True, created_at=now,
    ))  # fmt: skip
    # Clients only get a check when a champion moves (spec 15.1).
    if watch.segment != "client" and not watch.trigger_reason:
        watch.trigger_reason, watch.triggered_at = "events", now
    return True


async def _apply(session: AsyncSession, run: StudioRunRecord, output: dict[str, Any], now: datetime) -> dict[str, int]:
    tally = {"participations": 0, "new": 0, "to_confirm": 0, "triggers": 0, "no_company": 0, "skipped": 0, "event_facts": 0}
    raw = output.get("participations")
    items = [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
    tally["participations"] = len(items)
    not_found = output.get("not_found")
    tally["not_found"] = len(not_found) if isinstance(not_found, list) else 0
    event = await session.get(EventRecord, uuid.UUID(str((run.request or {}).get("event_id"))))
    if event is None:
        return tally
    tally["event_facts"] = len(proposed_auto.fill_facts(event, output.get("event"), now))  # E52-1: blank date and website of a Proposed event
    today = now.date()
    domains = await find_by_domains(session, [root_domain(item.get("domain")) for item in items])
    watch_rows = (await session.scalars(select(IntentWatchRecord))).all()
    by_company = {row.company_id: row for row in watch_rows if row.company_id}
    by_domain = {row.domain: row for row in watch_rows}
    for item in items:
        role = str(item.get("role") or "")
        try:
            year = int(item.get("edition_year") or edition_of(event, today))
        except (TypeError, ValueError):
            year = edition_of(event, today)
        if role not in ROLES:
            tally["skipped"] += 1
            continue
        domain = root_domain(item.get("domain"))
        deal_id = _uuid(item.get("deal_id"))
        deal = await session.get(DealRecord, deal_id) if deal_id else None
        watch = by_domain.get(domain)
        company_id = domains.get(domain) or (deal.company_id if deal else None) or (watch.company_id if watch else None)
        if company_id is None:
            tally["no_company"] += 1
            continue
        watch = watch or by_company.get(company_id)
        confirmed = not (item.get("matched_on") == "name" and is_short_name(item.get("company") or item.get("matched_text")))
        url = item.get("source_url")
        source_url = url if isinstance(url, str) and url.startswith(("http://", "https://")) else None
        people = people_of(item)
        inserted = await session.execute(
            insert(EventParticipationRecord).values(
                id=uuid.uuid4(), event_id=event.id, company_id=company_id, deal_id=deal.id if deal else (watch.deal_id if watch else None), edition_year=year, role=role, event_date=str(item.get("event_date") or "") or None,
                source_url=source_url, matched_on=item.get("matched_on"), matched_text=item.get("matched_text"), confirmed=confirmed, captured_at=now, **_person_columns(people),
            ).on_conflict_do_nothing(index_elements=["event_id", "company_id", "edition_year", "role"])
        )  # fmt: skip
        if not inserted.rowcount:
            # A later sweep that now names people adds them to the row it found before, once; nothing else about the row changes.
            if people:
                await session.execute(update(EventParticipationRecord).where(
                    EventParticipationRecord.event_id == event.id, EventParticipationRecord.company_id == company_id, EventParticipationRecord.edition_year == year,
                    EventParticipationRecord.role == role, EventParticipationRecord.person_name.is_(None),
                ).values(**_person_columns(people)))  # fmt: skip
            continue
        tally["new"] += 1
        if not confirmed:
            tally["to_confirm"] += 1
        elif announce(session, event, role, year, source_url, watch, today, now):
            tally["triggers"] += 1
    return tally


def people_of(item: dict[str, Any]) -> list[dict[str, str | None]]:
    """The people a sweep named for one company, as [{name, title}]. Missing, or not a list of objects with a name: none, as before people were sent."""
    raw = item.get("people")
    found: list[dict[str, str | None]] = []
    for person in raw if isinstance(raw, list) else []:
        name = str(person.get("name") or "").strip() if isinstance(person, dict) else ""
        if name:
            found.append({"name": name, "title": str(person.get("title") or "").strip() or None})
    return found


def _person_columns(people: list[dict[str, str | None]]) -> dict[str, Any]:
    return {"person_name": people[0]["name"], "title": people[0]["title"], "people": people} if people else {}


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime | None = None, partial: bool = False) -> None:
    """End a sweep, taking in what it found once."""
    at = now or utc_now_naive()
    swept: EventRecord | None = None
    if output and run.ingested_at is None:
        tally = await _apply(session, run, output, at)
        run.ingested_at = at
        run.counts = {**(run.counts or {}), **tally, "partial": partial, "duration_sec": int((at - run.started_at).total_seconds()) if run.started_at else None}
        run.health = output.get("health") if isinstance(output.get("health"), dict) else run.health
        if not partial and status != "failed":  # E52-2: a Proposed event with participants gets its fit score without anyone asking
            swept = await session.get(EventRecord, uuid.UUID(str((run.request or {}).get("event_id"))))
            if swept is not None:
                await session.flush()
                run.counts = {**(run.counts or {}), "fit_queued": await proposed_auto.auto_fit(session, swept, at)}
    run.status, run.ended_at, run.error = status, at, error
    if swept is not None:  # a good sweep is one audit moment (after_import); saved first so an audit that cannot start cannot undo it
        await session.commit()
        await audit_call.after_import(session, swept)
