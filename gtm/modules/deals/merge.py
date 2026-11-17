"""Merge two deals at one account into one (Rakesh, 10 Nov). Only the Head of Sales and admins; a person picks the survivor; nothing is automatic.

What moves from the other deal to the survivor: every record that hangs on a deal (activities, meetings, documents, stage history, the
deal cycle's drafts, reminders, commitments and meetings, intent, tasks, ...), and the other deal's people who aren't on the survivor
already. The survivor's own values stay; an empty one takes the other deal's. What stays behind on the other deal, which is soft-deleted
and never hard-deleted: its own deal-cycle state, its Recotap push, and a duplicate of something the survivor has (a person, a document with
the same file). Each merge is written to ``deal_merges`` with the id of every row it moved, so it can be undone for 7 days.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, ForeignKey, func, select, table, update
from sqlalchemy import column as c
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.deals.models import DealContactRecord, DealRecord
from gtm.platform.auth import Actor
from gtm.platform.db import Base
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable

UNDO_DAYS = 7
# Tables whose rows hang on a deal by ``deal_id`` and have an ``id``: moved whole. (Tasks hang on it by entity, below.)
MOVED = (
    "activities", "call_recordings", "campaign_pause", "company_stage_milestones", "custom_demos", "deal_commitment", "deal_cycle_documents", "deal_cycle_drafts",
    "deal_cycle_meetings", "deal_cycle_reminders", "deal_documents", "deal_stage_history", "deal_stage_note", "deal_stage_requests", "event_lead_details", "event_participations", "expansion_plays",
    "intent_alerts", "intent_signal", "intent_watch", "meetings", "salesnav_watch_queue",
)  # fmt: skip
# Every other table with a deal_id, and why it isn't moved. A new table with a deal_id must be in one list or the other (a test checks).
STAYS = {
    "deal_contacts": "people are moved one by one, those the survivor lacks",
    "deal_cycle_state": "one per deal: the other deal's stays with it",
    "recotap_deal_pushes": "one per deal: the other deal's stays with it",
    "expansion_milestones": "Marketing's record that this Closed Won deal went live; it hangs on the customer account, the deal id is only its source, and one per deal and kind is unique",
    "deal_contact_detach_backup_124": "a past clean-up's backup",
    "deal_contact_detach_backup_211": "a past clean-up's backup",
    "deal_contact_detach_backup_212": "a past clean-up's backup",
}
# The survivor takes these from the other deal only when its own is empty.
FILL = (
    "description", "geography", "value", "currency_code", "first_year_acv", "close_date_est", "close_date", "meeting_booked_with", "meeting_booked_from", "source",
    "tags", "use_case", "is_marketing_lead", "marketing_source", "marketing_attribution", "intent_score", "intent_trend", "high_intent", "high_intent_payload", "motion_fit",
    "mql_qualified_at", "mql_reason", "last_activity_at", "qualification",
)  # fmt: skip
_TASKS = table("tasks", c("id", UUID), c("entity_type"), c("entity_id", UUID))
_ACTIVITIES = table("activities", c("id", UUID), c("deal_id", UUID), c("type"), c("source"), c("content"), c("created_at", DateTime), c("created_by_id", UUID))


class DealMergeRecord(Base):
    __tablename__ = "deal_merges"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    survivor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deals.id"))
    loser_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deals.id"))
    merged_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    merged_at: Mapped[datetime] = mapped_column(DateTime)
    undo_until: Mapped[datetime] = mapped_column(DateTime)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime)
    undone_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    journal: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


def may_merge(actor: Actor) -> bool:
    """The Head of Sales and admins (the AE of the deal cannot, and neither can an SDR)."""
    return actor.is_admin and not actor.impersonated_by


def _empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


KEY = {"deal_cycle_meetings": "meeting_id", "event_lead_details": "lead_id"}  # the tables keyed by something other than ``id``


def _on(name: str) -> Any:
    return table(name, c(KEY.get(name, "id"), UUID), c("deal_id", UUID))


def _key(t: Any) -> Any:
    return t.c[KEY.get(t.name, "id")]


async def _pair(session: AsyncSession, survivor_id: uuid.UUID, other_id: uuid.UUID) -> tuple[DealRecord, DealRecord]:
    if survivor_id == other_id:
        raise Unprocessable("Pick two different deals.")
    survivor, other = await session.get(DealRecord, survivor_id), await session.get(DealRecord, other_id)
    if survivor is None or other is None or survivor.deleted_at is not None or other.deleted_at is not None:
        raise NotFound("That deal isn't there, or it has been deleted or merged already.")
    if survivor.company_id != other.company_id or survivor.pipeline_type != other.pipeline_type or survivor.workspace != other.workspace:
        raise Unprocessable("Only two deals at the same account can be merged. Merge the accounts first if they are the same company.")
    return survivor, other


async def preview(session: AsyncSession, survivor_id: uuid.UUID, other_id: uuid.UUID) -> dict[str, Any]:
    """What would move, and what the survivor would take, with nothing changed."""
    survivor, other = await _pair(session, survivor_id, other_id)
    moves: dict[str, int] = {}
    for name in MOVED:
        t = _on(name)
        count = await session.scalar(select(func.count()).select_from(t).where(t.c.deal_id == other.id))
        if count:
            moves[name] = count
    mine = set((await session.scalars(select(DealContactRecord.contact_id).where(DealContactRecord.deal_id == survivor.id))).all())
    theirs = set((await session.scalars(select(DealContactRecord.contact_id).where(DealContactRecord.deal_id == other.id))).all())
    if theirs - mine:
        moves["people"] = len(theirs - mine)
    tasks = await session.scalar(select(func.count()).select_from(_TASKS).where(_TASKS.c.entity_type == "deal", _TASKS.c.entity_id == other.id))
    if tasks:
        moves["tasks"] = tasks
    fills = [name for name in FILL if _empty(getattr(survivor, name, None)) and not _empty(getattr(other, name, None))]
    return {"survivor": {"id": str(survivor.id), "name": survivor.name, "stage": survivor.stage}, "other": {"id": str(other.id), "name": other.name, "stage": other.stage},
            "moves": moves, "fills": fills, "undo_days": UNDO_DAYS}


async def _journal_move(session: AsyncSession, name: str, other_id: uuid.UUID, survivor_id: uuid.UUID) -> list[str]:
    t = _on(name)
    ids = list((await session.scalars(select(_key(t)).where(t.c.deal_id == other_id))).all())
    moved: list[str] = []
    for row_id in ids:  # one by one in a savepoint: a row that would duplicate one on the survivor (the same document file) stays behind
        try:
            async with session.begin_nested():
                await session.execute(update(t).where(_key(t) == row_id).values(deal_id=survivor_id))
            moved.append(str(row_id))
        except Exception:  # noqa: BLE001 - a unique key: the survivor has it already
            continue
    return moved


async def merge(session: AsyncSession, actor: Actor, survivor_id: uuid.UUID, other_id: uuid.UUID, now: datetime) -> DealMergeRecord:
    """Fold ``other`` into ``survivor``. The caller commits."""
    if not may_merge(actor):
        raise Forbidden("Only the Head of Sales and admins can merge deals.")
    survivor, other = await _pair(session, survivor_id, other_id)
    journal: dict[str, Any] = {"moved": {}, "people": [], "tasks": [], "filled": {}, "other_before": {"stage": other.stage, "deleted_at": None}}
    for name in MOVED:
        if moved := await _journal_move(session, name, other.id, survivor.id):
            journal["moved"][name] = moved
    mine = set((await session.scalars(select(DealContactRecord.contact_id).where(DealContactRecord.deal_id == survivor.id))).all())
    for link in (await session.scalars(select(DealContactRecord).where(DealContactRecord.deal_id == other.id))).all():
        if link.contact_id not in mine:
            await session.execute(update(DealContactRecord).where(DealContactRecord.deal_id == other.id, DealContactRecord.contact_id == link.contact_id).values(deal_id=survivor.id))
            journal["people"].append(str(link.contact_id))
    journal["tasks"] = [str(task_id) for task_id in (await session.scalars(select(_TASKS.c.id).where(_TASKS.c.entity_type == "deal", _TASKS.c.entity_id == other.id))).all()]
    if journal["tasks"]:
        await session.execute(update(_TASKS).where(_TASKS.c.entity_type == "deal", _TASKS.c.entity_id == other.id).values(entity_id=survivor.id))
    for name in FILL:
        if _empty(getattr(survivor, name, None)) and not _empty(getattr(other, name, None)):
            journal["filled"][name] = _plain(getattr(survivor, name, None))
            setattr(survivor, name, getattr(other, name))
    survivor.updated_at = other.updated_at = other.deleted_at = now
    await session.flush()
    for deal in (survivor, other):
        deal.stakeholder_count = await session.scalar(select(func.count()).select_from(DealContactRecord).where(DealContactRecord.deal_id == deal.id)) or 0
    record = DealMergeRecord(id=uuid.uuid4(), survivor_id=survivor.id, loser_id=other.id, merged_by_id=actor.user_id, merged_at=now, undo_until=now + timedelta(days=UNDO_DAYS),
                             summary={"survivor": survivor.name, "other": other.name, "moved": {name: len(ids) for name, ids in journal["moved"].items()}, "people": len(journal["people"]), "tasks": len(journal["tasks"]), "filled": sorted(journal["filled"])},
                             journal=journal)  # fmt: skip
    session.add(record)
    await session.execute(_ACTIVITIES.insert().values(id=uuid.uuid4(), deal_id=survivor.id, type="note", source="system", content=f"Merged from \"{other.name}\" by {actor.name}. {sum(len(v) for v in journal['moved'].values())} records moved over; it can be undone until {record.undo_until:%b %d}.", created_at=now, created_by_id=actor.user_id))
    await session.flush()
    return record


def _plain(value: Any) -> Any:
    return value.isoformat() if isinstance(value, (datetime,)) or hasattr(value, "isoformat") else float(value) if hasattr(value, "as_tuple") else value


async def undo(session: AsyncSession, actor: Actor, merge_id: uuid.UUID, now: datetime) -> DealMergeRecord:
    """Put back exactly what a merge moved, within 7 days. The caller commits."""
    if not may_merge(actor):
        raise Forbidden("Only the Head of Sales and admins can undo a merge.")
    record = await session.get(DealMergeRecord, merge_id)
    if record is None:
        raise NotFound("That merge isn't there.")
    if record.undone_at is not None:
        raise Conflict("That merge was undone already.")
    if now > record.undo_until:
        raise Conflict(f"A merge can be undone for {UNDO_DAYS} days, and that time has passed.")
    survivor, other = await session.get(DealRecord, record.survivor_id), await session.get(DealRecord, record.loser_id)
    if survivor is None or other is None or survivor.deleted_at is not None:
        raise Conflict("Those deals have changed since: the survivor is gone.")
    for name, ids in (record.journal.get("moved") or {}).items():
        t = _on(name)
        await session.execute(update(t).where(_key(t).in_([uuid.UUID(i) for i in ids]), t.c.deal_id == survivor.id).values(deal_id=other.id))
    for contact_id in record.journal.get("people") or []:
        await session.execute(update(DealContactRecord).where(DealContactRecord.deal_id == survivor.id, DealContactRecord.contact_id == uuid.UUID(contact_id)).values(deal_id=other.id))
    if record.journal.get("tasks"):
        await session.execute(update(_TASKS).where(_TASKS.c.id.in_([uuid.UUID(i) for i in record.journal["tasks"]]), _TASKS.c.entity_id == survivor.id).values(entity_id=other.id))
    for name, before in (record.journal.get("filled") or {}).items():
        setattr(survivor, name, _restore(name, before))
    other.deleted_at = None
    survivor.updated_at = other.updated_at = now
    for deal in (survivor, other):
        deal.stakeholder_count = await session.scalar(select(func.count()).select_from(DealContactRecord).where(DealContactRecord.deal_id == deal.id)) or 0
    record.undone_at, record.undone_by_id = now, actor.user_id
    await session.execute(_ACTIVITIES.insert().values(id=uuid.uuid4(), deal_id=survivor.id, type="note", source="system", content=f"The merge of \"{other.name}\" was undone by {actor.name}.", created_at=now, created_by_id=actor.user_id))
    await session.flush()
    return record


def _restore(name: str, value: Any) -> Any:
    """A date or time kept as text goes back to what the column holds."""
    column = DealRecord.__mapper__.columns[name]
    if isinstance(value, str) and "Date" in type(column.type).__name__:
        return datetime.fromisoformat(value) if "Time" in type(column.type).__name__ else datetime.fromisoformat(value).date()
    return value


async def merges_of(session: AsyncSession, deal_id: uuid.UUID) -> list[DealMergeRecord]:
    return list((await session.scalars(select(DealMergeRecord).where((DealMergeRecord.survivor_id == deal_id) | (DealMergeRecord.loser_id == deal_id)).order_by(DealMergeRecord.merged_at.desc()))).all())
