"""Action items = the Marketing tasks (workspace marketing), filed under a motion by their program and a channel by their channel.

This is the only place the panel reads ``tasks``. Until the task columns ``program``/``channel`` (and ``approver_id``, ``done_when``, ``approved_at``)
exist, it reads the program from the task's payload (how stand-alone Marketing tasks store it today) and finds no channel, approver or approval, so
the pages work on both shapes and show nothing rather than a wrong number.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Text, column, func, literal, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement

from gtm.platform.types import utc_now_naive

_OPTIONAL = ("program", "channel", "approver_id", "done_when", "approved_at")
_cache: dict[str, frozenset[str]] = {}


async def _present(session: AsyncSession) -> frozenset[str]:
    if "cols" not in _cache:
        rows = await session.execute(select(column("column_name")).select_from(table("columns", schema="information_schema")).where(
            column("table_name") == "tasks", column("column_name").in_(_OPTIONAL)))
        _cache["cols"] = frozenset(r[0] for r in rows)
    return _cache["cols"]


@dataclass
class Item:
    id: uuid.UUID
    title: str
    program: str | None
    channel: str | None
    owner_id: uuid.UUID | None
    approver_id: uuid.UUID | None
    due_at: datetime | None
    completed: bool
    awaiting_approval: bool
    done_when: str | None
    overdue: bool


async def read(session: AsyncSession, *, now: datetime | None = None) -> list[Item]:
    """Every Marketing task that carries a program, newest due first. Dismissed ones are left out."""
    cols = await _present(session)
    now = now or utc_now_naive()
    t = table("tasks", column("id", UUID), column("title"), column("status"), column("due_at"), column("assigned_to_id", UUID), column("action_payload", JSONB), column("workspace"))
    def opt(name: str, kind=Text) -> ColumnElement:
        return column(name, kind) if name in cols else literal(None)
    program = func.coalesce(opt("program"), t.c.action_payload["program"].astext) if "program" in cols else t.c.action_payload["program"].astext
    channel = func.coalesce(opt("channel"), t.c.action_payload["channel"].astext) if "channel" in cols else t.c.action_payload["channel"].astext
    approver = column("approver_id", UUID) if "approver_id" in cols else literal(None)
    approved = column("approved_at") if "approved_at" in cols else literal(None)
    done_when = column("done_when", Text) if "done_when" in cols else literal(None)
    query = select(t.c.id, t.c.title, t.c.status, t.c.due_at, t.c.assigned_to_id, program.label("program"), channel.label("channel"), approver.label("approver"), approved.label("approved"), done_when.label("done_when")).where(
        t.c.workspace == "marketing", t.c.status != "dismissed", program.is_not(None))
    items = []
    for r in (await session.execute(query)).all():
        completed = r.status == "completed"
        waiting = completed and r.approver is not None and r.approved is None
        items.append(Item(r.id, r.title, r.program, r.channel, r.assigned_to_id, r.approver, r.due_at, completed and not waiting, waiting, r.done_when,
                          overdue=not completed and r.due_at is not None and r.due_at < now))
    return items


def counts(items: list[Item], start: datetime, end: datetime) -> tuple[int, int, int]:
    """Done, due and overdue among the items due in the period. Overdue = open and past due; due = open and still to come."""
    done = due = overdue = 0
    for i in items:
        if i.due_at is None or not (start <= i.due_at < end):
            continue
        if i.completed or i.awaiting_approval:
            done += 1
        elif i.overdue:
            overdue += 1
        else:
            due += 1
    return done, due, overdue
