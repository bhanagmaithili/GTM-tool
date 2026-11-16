"""The booth schedule: times with a named host, the meetings booked into them, and the ones nobody has confirmed as the event gets close.

A booth meeting has the ``event_meeting`` type, so the deal cycle never makes a deal from it (dealcycle/meetings.py). A demo booked afterwards is
an ordinary demo and starts a deal the way it always did.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import Boolean, DateTime, String, Text, column, func, select, table, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events import accounts_match as match
from gtm.modules.events import accounts_service as service
from gtm.modules.events import accounts_vocab as v
from gtm.modules.events.accounts_models import EventAccountRecord as _ea
from gtm.modules.events.accounts_models import EventBoothSlotRecord as Slot
from gtm.modules.events.accounts_schemas import BoothSchedule, BoothSlot, BoothSlotBook, BoothSlotChange, BoothSlotIn
from gtm.platform import workspace
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

_meetings = table(
    "meetings", column("id", UUID), column("title", String), column("company_id", UUID), column("scheduled_at", DateTime), column("ends_at", DateTime), column("status", String), column("meeting_type", String),
    column("event_id", UUID), column("owner_user_id", UUID), column("is_internal", Boolean), column("manually_linked", Boolean), column("created_at", DateTime), column("updated_at", DateTime), column("workspace", String), column("pre_brief", Text),
)  # fmt: skip


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


async def _slot(session: AsyncSession, event_id: uuid.UUID, slot_id: uuid.UUID) -> Slot:
    slot = await session.get(Slot, slot_id)
    if slot is None or slot.event_id != event_id:
        raise NotFound("That booth time doesn't exist.")
    return slot


async def _host(session: AsyncSession, user_id: uuid.UUID | None) -> None:
    if user_id and await session.scalar(select(UserRecord.id).where(UserRecord.id == user_id, UserRecord.is_active.is_(True))) is None:
        raise Unprocessable("A host must be an active teammate.")


async def create(session: AsyncSession, event_id: uuid.UUID, actor_id: uuid.UUID, body: BoothSlotIn) -> Slot:
    await service.event_of(session, event_id)
    if _utc(body.ends_at) <= _utc(body.starts_at):
        raise Unprocessable("A booth time must end after it starts.")
    await _host(session, body.host_user_id)
    slot = Slot(id=uuid.uuid4(), event_id=event_id, workspace=workspace.current(session), starts_at=_utc(body.starts_at), ends_at=_utc(body.ends_at), host_user_id=body.host_user_id, note=(body.note or "").strip() or None, created_by_id=actor_id, created_at=utc_now_naive())
    session.add(slot)
    await session.commit()
    return slot


async def change(session: AsyncSession, event_id: uuid.UUID, slot_id: uuid.UUID, body: BoothSlotChange) -> None:
    slot = await _slot(session, event_id, slot_id)
    if body.set_host:
        await _host(session, body.host_user_id)
        slot.host_user_id = body.host_user_id
    if body.note is not None:
        slot.note = body.note.strip() or None
    await session.commit()


async def remove_open(session: AsyncSession, event_id: uuid.UUID, slot_id: uuid.UUID) -> None:
    """Only a time with nothing booked into it can be taken off: a booked one is somebody's meeting."""
    slot = await _slot(session, event_id, slot_id)
    if slot.meeting_id is not None:
        raise Conflict("A meeting is booked in this time. Cancel or move the meeting first.")
    await session.delete(slot)
    await session.commit()


async def _refuse_waiting(session: AsyncSession, event_id: uuid.UUID, account_id: uuid.UUID | None) -> None:
    """A company still waiting for review (or ignored) is not on the event's list, so no booth time is booked for it."""
    if account_id is None:
        return
    waiting = await session.scalar(select(_ea.id).where(_ea.event_id == event_id, _ea.account_id == account_id, _ea.review_state != "approved", workspace.mine(_ea.workspace, session)).limit(1))
    if waiting is not None:
        raise Unprocessable("That company is waiting for review (or was ignored), so it isn't on this event's list yet.")


async def book(session: AsyncSession, event_id: uuid.UUID, slot_id: uuid.UUID, actor_id: uuid.UUID, body: BoothSlotBook) -> uuid.UUID:
    """Put a meeting in a time: a new booth meeting with an account, or one that already exists. Never makes a deal."""
    slot = await _slot(session, event_id, slot_id)
    if slot.meeting_id is not None:
        raise Conflict("A meeting is already booked in this time.")
    now = utc_now_naive()
    await _refuse_waiting(session, event_id, body.account_id)
    if body.meeting_id:
        row = (await session.execute(select(_meetings.c.id, _meetings.c.company_id, _meetings.c.meeting_type).where(_meetings.c.id == body.meeting_id))).first()
        if row is None:
            raise NotFound("That meeting doesn't exist.")
        await _refuse_waiting(session, event_id, row.company_id)
        # A demo or discovery keeps its type, so it still moves a deal the way it always did; only a plain meeting becomes a booth meeting.
        values: dict = {"event_id": event_id, "updated_at": now}
        if row.meeting_type in (None, "", "other"):
            values["meeting_type"] = v.EVENT_MEETING
        await session.execute(update(_meetings).where(_meetings.c.id == row.id).values(**values))
        slot.meeting_id, slot.account_id = row.id, body.account_id or row.company_id
    else:
        account = await session.get(AccountRecord, body.account_id) if body.account_id else None
        if body.account_id and account is None:
            raise NotFound("That account doesn't exist.")
        meeting_id = uuid.uuid4()
        title = (body.title or "").strip() or (f"Booth meeting: {account.name}" if account else "Booth meeting")
        await session.execute(_meetings.insert().values(
            id=meeting_id, title=title, company_id=account.id if account else None, scheduled_at=slot.starts_at, ends_at=slot.ends_at, status="scheduled", meeting_type=v.EVENT_MEETING, event_id=event_id,
            owner_user_id=slot.host_user_id or actor_id, is_internal=False, manually_linked=True, created_at=now, updated_at=now, workspace=workspace.current(session),
        ))  # fmt: skip
        slot.meeting_id, slot.account_id = meeting_id, account.id if account else None
    await session.commit()
    return slot.meeting_id


async def confirm(session: AsyncSession, event_id: uuid.UUID, slot_id: uuid.UUID) -> None:
    slot = await _slot(session, event_id, slot_id)
    if slot.meeting_id is None:
        raise Conflict("There is no meeting in this time to confirm.")
    slot.confirmed_at = utc_now_naive()
    await session.commit()


def _soon(event_start, today, days: int) -> bool:
    return event_start is not None and today <= event_start <= today + timedelta(days=days)


async def schedule(session: AsyncSession, event_id: uuid.UUID, *, can_edit: bool, now: datetime | None = None) -> BoothSchedule:
    at = now or utc_now_naive()
    event = await service.event_of(session, event_id)
    days = (await service.settings_of(session)).unconfirmed_meetings_days
    slots = (await session.scalars(select(Slot).where(Slot.event_id == event_id, workspace.mine(Slot.workspace, session)).order_by(Slot.starts_at, Slot.id))).all()
    titles = dict((await session.execute(select(_meetings.c.id, _meetings.c.title).where(_meetings.c.id.in_([s.meeting_id for s in slots if s.meeting_id])))).tuples().all()) if any(s.meeting_id for s in slots) else {}
    accounts = dict((await session.execute(select(AccountRecord.id, AccountRecord.name).where(AccountRecord.id.in_([s.account_id for s in slots if s.account_id])))).tuples().all()) if any(s.account_id for s in slots) else {}
    hosts = await match.user_names(session, {s.host_user_id for s in slots})
    items = [BoothSlot(id=s.id, event_id=s.event_id, starts_at=s.starts_at, ends_at=s.ends_at, host=PersonRef(id=s.host_user_id, name=hosts.get(s.host_user_id, "Someone")) if s.host_user_id else None, meeting_id=s.meeting_id,  # type: ignore[arg-type]
                      meeting_title=titles.get(s.meeting_id), account_id=s.account_id, account_name=accounts.get(s.account_id), confirmed=s.confirmed_at is not None, open=s.meeting_id is None, note=s.note) for s in slots]  # fmt: skip
    pending = [i for i in items if not i.open and not i.confirmed]
    return BoothSchedule(event_id=event_id, can_edit=can_edit, unconfirmed_days=days, unconfirmed=len(pending) if _soon(event.date_start, at.date(), days) else 0, open_slots=sum(1 for i in items if i.open), meetings=await session.scalar(select(func.count()).select_from(_meetings).where(_meetings.c.event_id == event_id)) or 0, items=items)


async def unconfirmed(session: AsyncSession, event_id: uuid.UUID, now: datetime | None = None) -> list[BoothSlot]:
    """The booked meetings nobody has confirmed, once the event is within its window (two days by default). Empty before then."""
    at = now or utc_now_naive()
    event = await service.event_of(session, event_id)
    days = (await service.settings_of(session)).unconfirmed_meetings_days
    if not _soon(event.date_start, at.date(), days):
        return []
    return [i for i in (await schedule(session, event_id, can_edit=False, now=at)).items if not i.open and not i.confirmed]
