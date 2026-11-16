"""An event's spend lines: read, add, change and remove, with one history row each. Nothing is converted, paid or sent."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events.models import EventApprovalRecord, EventRecord
from gtm.modules.events.spend_lines_models import EventSpendLineHistoryRecord, EventSpendLineRecord
from gtm.modules.events.spend_lines_schemas import (
    SUGGESTED_CATEGORIES, ApprovalChoice, SpendHistoryItem, SpendLine, SpendLineChange, SpendLineCreate, SpendLines,
)
from gtm.modules.events.spend_schemas import SpendAmount
from gtm.platform import workspace
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

_STATES = {"waiting": "waiting", "more_info": "needs more info", "approved": "approved", "rejected": "rejected", "withdrawn": "withdrawn"}


def cents(value: Decimal) -> int:
    return int((Decimal(value) * 100).to_integral_value())


def say(amount: Decimal, currency: str) -> str:
    return f"{currency} {Decimal(amount):,.2f}"


def totals(rows: list[EventSpendLineRecord]) -> list[SpendAmount]:
    """One total per currency. A currency's money is only ever added to the same currency's."""
    pots: dict[str, int] = defaultdict(int)
    for row in rows:
        pots[row.currency.upper()] += cents(row.amount)
    return [SpendAmount(currency=c, amount_cents=n) for c, n in sorted(pots.items())]


def _label(request: EventApprovalRecord) -> str:
    amount = f" {say(Decimal(request.amount_cents) / 100, request.currency)}" if request.amount_cents is not None else ""
    return f"{(request.description or request.kind.replace('_', ' ')).strip()[:60]}{amount} ({_STATES.get(request.status, request.status)})"


async def _event(session: AsyncSession, event_id: uuid.UUID) -> EventRecord:
    event = await session.get(EventRecord, event_id)
    if event is None:
        raise NotFound("That event doesn't exist.")
    return event


async def _line(session: AsyncSession, event_id: uuid.UUID, line_id: uuid.UUID) -> EventSpendLineRecord:
    row = await session.get(EventSpendLineRecord, line_id)
    if row is None or row.event_id != event_id or row.workspace != workspace.current(session):
        raise NotFound("That spend line doesn't exist on this event.")
    return row


async def _check_approval(session: AsyncSession, event_id: uuid.UUID, approval_id: uuid.UUID | None) -> None:
    if approval_id is None:
        return
    request = await session.get(EventApprovalRecord, approval_id)
    if request is None or request.event_id != event_id or request.workspace != workspace.current(session):
        raise Unprocessable("That approval request isn't one of this event's.")


def _log(session: AsyncSession, row: EventSpendLineRecord, kind: str, text: str, by_id: uuid.UUID | None, now: datetime) -> None:
    session.add(EventSpendLineHistoryRecord(id=uuid.uuid4(), event_id=row.event_id, line_id=row.id, kind=kind, text=text, by_id=by_id, at=now, workspace=row.workspace))


async def read(session: AsyncSession, event_id: uuid.UUID, can_edit: bool) -> SpendLines:
    await _event(session, event_id)
    ws = workspace.current(session)
    rows = list((await session.scalars(select(EventSpendLineRecord).where(EventSpendLineRecord.event_id == event_id, EventSpendLineRecord.workspace == ws).order_by(EventSpendLineRecord.spent_on.desc().nulls_last(), EventSpendLineRecord.created_at))).all())
    requests = list((await session.scalars(select(EventApprovalRecord).where(EventApprovalRecord.event_id == event_id, EventApprovalRecord.workspace == ws).order_by(EventApprovalRecord.created_at))).all())
    log = list((await session.scalars(select(EventSpendLineHistoryRecord).where(EventSpendLineHistoryRecord.event_id == event_id, EventSpendLineHistoryRecord.workspace == ws).order_by(EventSpendLineHistoryRecord.at.desc()))).all())
    wanted = {r.created_by_id for r in rows} | {h.by_id for h in log}
    names: dict[uuid.UUID, str] = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({w for w in wanted if w})))).all()) if any(wanted) else {}

    def person(user_id: uuid.UUID | None) -> PersonRef | None:
        return PersonRef(id=user_id, name=names.get(user_id, "Someone")) if user_id else None

    labels = {r.id: _label(r) for r in requests}
    lines = [SpendLine(id=r.id, description=r.description, category=r.category, amount=r.amount, currency=r.currency, vendor=r.vendor, spent_on=r.spent_on, approval_id=r.approval_id, approval_label=labels.get(r.approval_id) if r.approval_id else None, added_by=person(r.created_by_id)) for r in rows]
    return SpendLines(
        can_edit=can_edit, lines=lines, totals=totals(rows), categories=list(SUGGESTED_CATEGORIES), approvals=[ApprovalChoice(id=r.id, label=labels[r.id]) for r in requests],
        history=[SpendHistoryItem(id=h.id, kind=h.kind, text=h.text, by=person(h.by_id), at=h.at) for h in log],  # type: ignore[arg-type]
    )


async def add(session: AsyncSession, event_id: uuid.UUID, body: SpendLineCreate, by_id: uuid.UUID | None, now: datetime) -> EventSpendLineRecord:
    await _event(session, event_id)
    await _check_approval(session, event_id, body.approval_id)
    row = EventSpendLineRecord(id=uuid.uuid4(), event_id=event_id, workspace=workspace.current(session), description=body.description, category=body.category, amount=body.amount, currency=body.currency, vendor=body.vendor, spent_on=body.spent_on, approval_id=body.approval_id, created_by_id=by_id, created_at=now, updated_at=now)
    session.add(row)
    _log(session, row, "added", f"Added {row.description}: {say(row.amount, row.currency)}", by_id, now)
    await session.flush()
    return row


async def change(session: AsyncSession, event_id: uuid.UUID, line_id: uuid.UUID, body: SpendLineChange, by_id: uuid.UUID | None, now: datetime) -> None:
    row = await _line(session, event_id, line_id)
    if "approval_id" in body.model_fields_set:
        await _check_approval(session, event_id, body.approval_id)
    before = (say(row.amount, row.currency), row.description)
    notes: list[str] = []
    for key in body.model_fields_set:
        value: Any = getattr(body, key)
        if value is None and key in ("description", "amount", "currency"):
            continue  # these can't be emptied
        if getattr(row, key) != value:
            setattr(row, key, value)
            notes.append(key.replace("_", " "))
    if not notes:
        return
    row.updated_at = now
    money = f", now {say(row.amount, row.currency)} (was {before[0]})" if before[0] != say(row.amount, row.currency) else ""
    _log(session, row, "changed", f"Changed {before[1]}: {', '.join(sorted(notes))}{money}", by_id, now)
    await session.flush()


async def remove(session: AsyncSession, event_id: uuid.UUID, line_id: uuid.UUID, by_id: uuid.UUID | None, now: datetime) -> None:
    row = await _line(session, event_id, line_id)
    _log(session, row, "removed", f"Removed {row.description}: {say(row.amount, row.currency)}", by_id, now)
    await session.delete(row)
    await session.flush()


async def by_event(session: AsyncSession, event_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[SpendAmount]]:
    """Per event, one total per currency, for the Event spend page."""
    if not event_ids:
        return {}
    ws = workspace.current(session)
    rows = (await session.scalars(select(EventSpendLineRecord).where(EventSpendLineRecord.event_id.in_(event_ids), EventSpendLineRecord.workspace == ws))).all()
    grouped: dict[uuid.UUID, list[EventSpendLineRecord]] = defaultdict(list)
    for row in rows:
        grouped[row.event_id].append(row)
    return {event_id: totals(found) for event_id, found in grouped.items()}
