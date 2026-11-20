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

from gtm.modules.marketing_plan.overdue import OPEN_STATUSES, is_overdue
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
    item_type: str | None = None
    source: str | None = None
    source_ref: str | None = None
    plan_status: str | None = None
    published_link: str | None = None
    done_at: datetime | None = None
    campaign_ref: str | None = None
    owner_role: str | None = None
    approver_role: str | None = None
    account_id: str | None = None
    recurrence: str | None = None
    updated_at: datetime | None = None


async def read(session: AsyncSession, *, now: datetime | None = None, unfiled: bool = False) -> list[Item]:
    """Every Marketing task that carries a program (with ``unfiled``: also those with none, so the overdue list sees them). Dismissed ones are left out."""
    cols = await _present(session)
    now = now or utc_now_naive()
    t = table("tasks", column("id", UUID), column("title"), column("status"), column("due_at"), column("completed_at"), column("updated_at"), column("recurrence"), column("assigned_to_id", UUID), column("action_payload", JSONB), column("workspace"))
    def opt(name: str, kind=Text) -> ColumnElement:
        return column(name, kind) if name in cols else literal(None)
    program = func.coalesce(opt("program"), t.c.action_payload["program"].astext) if "program" in cols else t.c.action_payload["program"].astext
    channel = func.coalesce(opt("channel"), t.c.action_payload["channel"].astext) if "channel" in cols else t.c.action_payload["channel"].astext
    approver = column("approver_id", UUID) if "approver_id" in cols else literal(None)
    approved = column("approved_at") if "approved_at" in cols else literal(None)
    done_when = column("done_when", Text) if "done_when" in cols else literal(None)
    query = select(t.c.id, t.c.title, t.c.action_payload["item_type"].astext.label("item_type"), t.c.action_payload["source"].astext.label("source"), t.c.action_payload["source_ref"].astext.label("source_ref"), t.c.action_payload["plan_status"].astext.label("plan_status"), t.c.action_payload["published_link"].astext.label("published_link"), t.c.action_payload["campaign_ref"].astext.label("campaign_ref"), t.c.action_payload["owner_role"].astext.label("owner_role"), t.c.action_payload["approver_role"].astext.label("approver_role"), t.c.action_payload["account_id"].astext.label("account_id"), t.c.completed_at, t.c.updated_at, t.c.recurrence, t.c.status, t.c.due_at, t.c.assigned_to_id, program.label("program"), channel.label("channel"), approver.label("approver"), approved.label("approved"), done_when.label("done_when")).where(
        t.c.workspace == "marketing", t.c.status != "dismissed", *([] if unfiled else [program.is_not(None)]))
    items = []
    for r in (await session.execute(query)).all():
        completed = r.status == "completed"
        waiting = r.status == "needs_approval"  # My day's rule: a task parked at Needs approval (flow.gate parks it there); the old rule read completed tasks with an approver and no approval date and could say 0 while My day showed some
        items.append(Item(r.id, r.title, r.program, r.channel, r.assigned_to_id, r.approver, r.due_at, completed and not waiting, waiting, r.done_when,
                          overdue=is_overdue(r.status, r.due_at, now), item_type=r.item_type, source=r.source, source_ref=r.source_ref,
                          plan_status=r.plan_status, published_link=r.published_link, done_at=r.completed_at if completed else None, campaign_ref=r.campaign_ref, owner_role=r.owner_role, approver_role=r.approver_role, account_id=r.account_id, recurrence=r.recurrence, updated_at=r.updated_at))
    return items


async def overdue_by_channel(session: AsyncSession, *, now: datetime | None = None) -> dict[str, int]:
    """Open past-due Marketing tasks per channel text, counted in the database in ONE grouped query (the Sequences page needs only these counts, not every plan item). The same tasks ``read`` marks overdue
    (workspace, not dismissed, carries a program, open and past due), a test-titled task left out like everywhere else. Keys are the channel texts as stored; callers match them loosely."""
    from gtm.modules.content import queues  # lazy, like the task repo below

    cols = await _present(session)
    now = now or utc_now_naive()
    t = table("tasks", column("title"), column("status"), column("due_at"), column("action_payload", JSONB), column("workspace"))
    program = func.coalesce(column("program", Text), t.c.action_payload["program"].astext) if "program" in cols else t.c.action_payload["program"].astext
    channel = func.coalesce(column("channel", Text), t.c.action_payload["channel"].astext) if "channel" in cols else t.c.action_payload["channel"].astext
    query = select(channel, func.count()).where(t.c.workspace == "marketing", t.c.status != "dismissed", program.is_not(None), channel.is_not(None), t.c.status.in_(OPEN_STATUSES), t.c.due_at.is_not(None), t.c.due_at < now,
                                                func.coalesce(t.c.title, "").op("!~")(queues.TEST_TITLE)).group_by(channel)
    return {name: int(n) for name, n in (await session.execute(query)).all() if name}


def counts(items: list[Item], start: datetime, end: datetime) -> tuple[int, int, int]:
    """Done, due and overdue. Done and due are the items due in the period; overdue is every open past-due item, whatever the period (the My day rule)."""
    done = due = overdue = 0
    for i in items:
        if i.overdue:
            overdue += 1
        elif i.due_at is not None and start <= i.due_at < end:
            if i.completed or i.awaiting_approval:
                done += 1
            else:
                due += 1
    return done, due, overdue


# --- writes: the plan's own way into the Marketing tasks. A new task is a normal Marketing task (workspace marketing), so it lands in its owner's My day and Tasks.

_FIELD_COLUMNS = {"title": "title", "channel": "channel", "owner_id": "assigned_to_id", "approver_id": "approver_id", "due_at": "due_at", "done_when": "done_when", "recurrence": "recurrence"}


async def writable(session: AsyncSession) -> bool:
    """The task plan fields (program, channel, approver, done when) exist; before they do, the plan cannot file items."""
    return {"program", "channel", "approver_id", "done_when"} <= await _present(session)


def _naive(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=None) if value is not None and value.tzinfo else value


async def create(session: AsyncSession, *, program: str, by: uuid.UUID, title: str, channel: str | None, owner_id: uuid.UUID | None, approver_id: uuid.UUID | None,
                 due_at: datetime | None, done_when: str | None, recurrence: str | None, item_type: str, extra: dict | None = None, unassigned: bool = False) -> uuid.UUID:
    extra = {k: v for k, v in (extra or {}).items() if v}
    from gtm.modules.tasks.repo import tasks

    task_id, now = uuid.uuid4(), utc_now_naive()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=title, status="open", priority="medium", source="manual", due_at=_naive(due_at),
        assigned_to_id=None if unassigned else (owner_id or by), created_by_id=by, program=program, channel=channel, approver_id=approver_id, done_when=done_when, recurrence=recurrence,
        action_payload={"item_type": item_type, **extra}, created_at=now, updated_at=now, workspace="marketing",
    ))  # fmt: skip
    return task_id


async def current(session: AsyncSession, task_id: uuid.UUID) -> dict | None:
    """The plan fields of one Marketing task that carries a program, keyed by the names the panel uses; None if it is not one."""
    from gtm.modules.tasks.repo import tasks

    r = (await session.execute(select(tasks).where(tasks.c.id == task_id, tasks.c.workspace == "marketing", tasks.c.status != "dismissed"))).mappings().first()
    if r is None or not r["program"]:
        return None
    return {"program": r["program"], **{k: r[col] for k, col in _FIELD_COLUMNS.items()}}


async def change(session: AsyncSession, task_id: uuid.UUID, values: dict) -> None:
    from gtm.modules.tasks.repo import tasks

    row = {_FIELD_COLUMNS[k]: (_naive(v) if k == "due_at" else v) for k, v in values.items()}
    await session.execute(tasks.update().where(tasks.c.id == task_id).values(**row, updated_at=utc_now_naive()))


async def rename_channel(session: AsyncSession, program: str, old: str, new: str) -> None:
    """A renamed channel keeps its tasks: they are filed by the channel's name."""
    from gtm.modules.tasks.repo import tasks

    await session.execute(tasks.update().where(tasks.c.workspace == "marketing", tasks.c.program == program, tasks.c.channel == old).values(channel=new))


async def open_under(session: AsyncSession, program: str, channel: str) -> int:
    return sum(1 for i in await read(session) if i.program == program and i.channel == channel and not i.completed)


async def merge_payload(session: AsyncSession, task_id: uuid.UUID, values: dict) -> None:
    """Set keys inside the task's payload (the type, source, status and link live there) without touching the rest."""
    from sqlalchemy import cast

    from gtm.modules.tasks.repo import tasks

    clean = {k: v for k, v in values.items() if v is not None}
    drop = [k for k, v in values.items() if v is None]
    expr = func.coalesce(tasks.c.action_payload, literal({}, JSONB)).op("||")(literal(clean, JSONB))
    for key in drop:
        expr = expr.op("-")(cast(key, Text))
    await session.execute(tasks.update().where(tasks.c.id == task_id).values(action_payload=expr, updated_at=utc_now_naive()))


async def complete(session: AsyncSession, task_id: uuid.UUID) -> None:
    from gtm.modules.tasks.repo import tasks

    now = utc_now_naive()
    await session.execute(tasks.update().where(tasks.c.id == task_id).values(status="completed", completed_at=now, updated_at=now))


async def payload_of(session: AsyncSession, task_id: uuid.UUID) -> dict:
    from gtm.modules.tasks.repo import tasks

    return dict((await session.scalar(select(tasks.c.action_payload).where(tasks.c.id == task_id))) or {})


async def resume_recurring(session: AsyncSession, program: str, channel: str) -> int:
    """A channel restarted: every recurring series under it that has no open item gets its next one (made from the latest finished one). Nothing is made twice."""
    from gtm.modules.tasks import flow
    from gtm.modules.tasks.recurrence import RECURRENCES
    from gtm.modules.tasks.repo import tasks

    rows = (await session.execute(select(tasks.c.id, tasks.c.title, tasks.c.assigned_to_id, tasks.c.status, tasks.c.due_at).where(
        tasks.c.workspace == "marketing", tasks.c.program == program, tasks.c.channel == channel, tasks.c.recurrence.in_(RECURRENCES), tasks.c.status != "dismissed"))).all()
    series: dict[tuple, list] = {}
    for r in rows:
        series.setdefault((r.title, r.assigned_to_id), []).append(r)
    made = 0
    for group in series.values():
        if any(r.status != "completed" for r in group):
            continue  # still has an open (or waiting) item: it carries on by itself
        latest = max(group, key=lambda r: (r.due_at is None, r.due_at))
        if await flow.spawn_next(session, latest.id) is not None:
            made += 1
    return made
