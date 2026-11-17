"""CRM record readers about ONE event (part b): the event's checklist, its account list, the meetings on those accounts and its spend.

The tile names its event in source_ref as ``<reader>:<event id>`` (the editor has an event picker). Read-only; Partnerships events are never read; a reader returns
(value, what it counted, as of) or None, and None shows no value.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Boolean, String, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan.models import TileRecord
from gtm.platform.types import utc_now_naive

Result = tuple[Decimal, str, datetime] | None
_companies = table("companies", column("id", UUID), column("name"), column("deleted_at"))
_SEEN = ("sales", "marketing")
MEETING_DAYS = 30  # no meeting is linked to an event, so the meetings on the event's accounts from its start to this many days later are counted, and the tile says so
CLOSED = ("done", "covered_by_package", "not_needed")  # the Events module's closed checklist statuses
_events = table("events", column("id", UUID), column("name"), column("date_start"), column("date_end"), column("workspace", String), column("expected_cost_cents"), column("currency", String))
_items = table("event_checklist_items", column("event_id", UUID), column("status", String), column("workspace", String))
_accounts = table("event_accounts", column("event_id", UUID), column("account_id", UUID), column("attending", Boolean), column("workspace", String))
_spend = table("event_spend_lines", column("event_id", UUID), column("amount"), column("currency", String), column("workspace", String))
_meetings = table("meetings", column("company_id", UUID), column("scheduled_at"), column("status", String), column("is_internal", Boolean), column("workspace", String))


def _real_accounts():
    """Accounts that are live and not ZZ TEST records, as every other reader counts them."""
    return select(_companies.c.id).where(_companies.c.deleted_at.is_(None), ~func.lower(_companies.c.name).like("zz test%"))


async def event_of(session: AsyncSession, event_id: uuid.UUID):
    """The event row when it is one the Marketing panel may read, else None."""
    return (await session.execute(select(_events).where(_events.c.id == event_id, _events.c.workspace.in_(_SEEN)))).first()


async def events_named(session: AsyncSession, name: str) -> list[uuid.UUID]:
    """The ids of the events the Marketing panel may read whose name contains this text (case-insensitive); the loader binds a tile only when exactly one matches."""
    return list((await session.scalars(select(_events.c.id).where(_events.c.workspace.in_(_SEEN), func.lower(_events.c.name).like(f"%{name.strip().lower()}%")))).all())


async def event_checklist(session: AsyncSession, tile: TileRecord, event) -> Result:
    total, done = (await session.execute(select(func.count(), func.count().filter(_items.c.status.in_(CLOSED))).where(_items.c.event_id == event.id, _items.c.workspace.in_(_SEEN)))).one()
    if not total:
        return None  # no checklist yet: nothing to be done of
    return Decimal(done), f"CRM: {event.name} checklist, {done} of {total} done", utc_now_naive()


async def event_accounts(session: AsyncSession, tile: TileRecord, event) -> Result:
    n = await session.scalar(select(func.count()).select_from(_accounts).where(_accounts.c.event_id == event.id, _accounts.c.workspace.in_(_SEEN), _accounts.c.attending.is_(True),
                                                                                    or_(_accounts.c.account_id.is_(None), _accounts.c.account_id.in_(_real_accounts())))) or 0  # a name not matched to an account yet still counts
    return Decimal(n), f"CRM: accounts on the {event.name} list", utc_now_naive()


async def event_meetings(session: AsyncSession, tile: TileRecord, event) -> Result:
    if event.date_start is None:
        return None
    start = datetime(event.date_start.year, event.date_start.month, event.date_start.day)
    on_list = select(_accounts.c.account_id).where(_accounts.c.event_id == event.id, _accounts.c.workspace.in_(_SEEN), _accounts.c.attending.is_(True), _accounts.c.account_id.in_(_real_accounts()))
    n = await session.scalar(select(func.count()).select_from(_meetings).where(
        _meetings.c.company_id.in_(on_list), _meetings.c.is_internal.is_(False), _meetings.c.status.in_(("scheduled", "completed")), _meetings.c.workspace.in_(_SEEN),
        _meetings.c.scheduled_at >= start, _meetings.c.scheduled_at < start + timedelta(days=MEETING_DAYS))) or 0
    return Decimal(n), f"CRM: meetings on {event.name} accounts from the event start to {MEETING_DAYS} days after (meetings are not linked to an event)", utc_now_naive()


async def event_spend(session: AsyncSession, tile: TileRecord, event) -> Result:
    rows = (await session.execute(select(_spend.c.currency, func.sum(_spend.c.amount)).where(_spend.c.event_id == event.id, _spend.c.workspace.in_(_SEEN)).group_by(_spend.c.currency))).all()
    if len(rows) != 1 or rows[0][1] is None:
        return None  # no spend yet, or several currencies: never summed across currencies
    budget = f", budget {Decimal(event.expected_cost_cents) / 100:,.0f} {event.currency}" if event.expected_cost_cents and event.currency == rows[0][0] else ""
    return Decimal(rows[0][1]), f"CRM: {event.name} spend in {rows[0][0]}{budget}", utc_now_naive()


EVENT_READERS = {
    "event_checklist": ("One event: checklist items done", event_checklist),
    "event_accounts": ("One event: accounts on its list", event_accounts),
    "event_meetings": ("One event: meetings on its accounts (first 30 days from the start)", event_meetings),
    "event_spend": ("One event: spend (one currency)", event_spend),
}


def split(ref: str | None) -> tuple[str, uuid.UUID | None]:
    """'event_spend:<id>' is ('event_spend', id); anything that is not a reader with an event id has no event."""
    name, _, arg = (ref or "").partition(":")
    try:
        return name, uuid.UUID(arg) if arg else None
    except ValueError:
        return name, None


async def choices(session: AsyncSession) -> list[dict]:
    """The events a tile can point at, soonest first: id, name and start date."""
    rows = (await session.execute(select(_events.c.id, _events.c.name, _events.c.date_start).where(_events.c.workspace.in_(_SEEN)).order_by(_events.c.date_start.desc().nulls_last()).limit(200))).all()
    return [{"id": r.id, "name": r.name, "starts": r.date_start} for r in rows]
