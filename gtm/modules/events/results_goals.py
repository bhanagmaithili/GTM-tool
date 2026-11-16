"""An event's goals: read them, and change them with one history line for every edit. Nothing here sends, converts or counts anything."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events.results_models import EventGoalHistoryRecord, EventGoalRecord
from gtm.modules.events.results_schemas import GoalHistoryItem, Goals, GoalsChange
from gtm.platform import workspace
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

_FIELDS = ("meetings", "demos", "pipeline_amount", "pipeline_currency", "cost_target", "cost_currency")
_LABELS = {"meetings": "meetings", "demos": "demos", "pipeline_amount": "pipeline", "pipeline_currency": "pipeline currency", "cost_target": "cost", "cost_currency": "cost currency"}


def _say(value: object) -> str:
    return "not set" if value is None else f"{Decimal(value):,.2f}" if isinstance(value, Decimal) else str(value)


def _same(new: object, old: object) -> bool:
    if new is None or old is None:
        return new is None and old is None
    return Decimal(str(new)) == Decimal(str(old)) if isinstance(new, Decimal | int) and not isinstance(new, bool) else new == old


async def read(session: AsyncSession, event_id: uuid.UUID) -> Goals:
    row = await session.scalar(select(EventGoalRecord).where(EventGoalRecord.event_id == event_id, EventGoalRecord.workspace == workspace.current(session)))
    return Goals(**{f: getattr(row, f) for f in _FIELDS}) if row else Goals()


async def history(session: AsyncSession, event_id: uuid.UUID) -> list[GoalHistoryItem]:
    rows = list((await session.scalars(select(EventGoalHistoryRecord).where(EventGoalHistoryRecord.event_id == event_id, EventGoalHistoryRecord.workspace == workspace.current(session)).order_by(EventGoalHistoryRecord.at.desc()))).all())
    wanted = {r.by_id for r in rows if r.by_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(wanted)))).tuples().all()) if wanted else {}
    return [GoalHistoryItem(id=r.id, text=r.text, by=PersonRef(id=r.by_id, name=names.get(r.by_id, "Someone")) if r.by_id else None, at=r.at) for r in rows]  # type: ignore[arg-type]


async def save(session: AsyncSession, event_id: uuid.UUID, body: GoalsChange, by_id: uuid.UUID | None, now: datetime) -> None:
    """Set the goals to exactly what is sent (an empty field clears that goal). An edit that changes nothing writes nothing."""
    ws = workspace.current(session)
    row = await session.scalar(select(EventGoalRecord).where(EventGoalRecord.event_id == event_id, EventGoalRecord.workspace == ws))
    if row is None:
        row = EventGoalRecord(id=uuid.uuid4(), event_id=event_id, workspace=ws, created_at=now, updated_at=now)
        session.add(row)
    notes: list[str] = []
    for field in _FIELDS:
        new, old = getattr(body, field), getattr(row, field)
        if not _same(new, old):
            notes.append(f"{_LABELS[field]} {_say(new)} (was {_say(old)})")
            setattr(row, field, new)
    if not notes:
        return
    row.updated_by_id, row.updated_at = by_id, now
    session.add(EventGoalHistoryRecord(id=uuid.uuid4(), event_id=event_id, workspace=ws, text="Goals changed: " + "; ".join(notes), by_id=by_id, at=now))
    await session.flush()
