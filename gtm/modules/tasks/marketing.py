"""Marketing's own tasks: not about a prospect, a deal or an account, with a program label from a list an admin edits.

A task here may link to an event or an account, or to nothing. The row is a normal task (workspace marketing, so only the Marketing workspace lists it), and it
completes, reschedules and comments through the same classic endpoints as every other task.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import column, select, table, update
from sqlalchemy.dialects.postgresql import UUID

from gtm.modules.tasks import repo
from gtm.modules.tasks.recurrence import Recurrence
from gtm.modules.tasks.repo import tasks
from gtm.modules.tasks.schemas import TaskItem
from gtm.platform import picklists, workspace
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/tasks", tags=["tasks"])

ENTITY, FIELD = "task", "marketing_program"
# Empty until an admin adds the team's programs in Settings: the list is theirs, not the code's.
PROGRAMS = picklists.register(ENTITY, FIELD, [], picklists.FieldMeta(
    title="Marketing programs",
    description="The programs Marketing's own tasks are filed under (a motion). Each program's channels are its own choices, offered as a second list on the task form.",
    values_from_label=True, items="Channels",
))  # fmt: skip
_events = table("events", column("id", UUID))
_companies = table("companies", column("id", UUID))
_users = table("users", column("id", UUID))


class ProgramOption(BaseModel):
    value: str
    label: str
    channels: list[str] = Field(default_factory=list, description="The program's channels, in the order an admin set them.")


class MarketingTaskChange(BaseModel):
    """Only the fields sent change. Sending null (or an empty text) clears a field."""

    title: str | None = Field(None, max_length=500)
    description: str | None = Field(None, max_length=5000)
    due_at: datetime | None = None
    assigned_to_id: uuid.UUID | None = None
    program: str | None = None
    channel: str | None = None
    approver_id: uuid.UUID | None = None
    done_when: str | None = Field(None, max_length=2000)
    recurrence: Recurrence | None = None
    depends_on_id: uuid.UUID | None = None


class MarketingTaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    description: str | None = Field(None, max_length=5000)
    due_at: datetime | None = None
    assigned_to_id: uuid.UUID | None = Field(None, description="The owner; you, when left out.")
    program: str | None = Field(None, description="One of the values of GET /tasks/programs.")
    channel: str | None = Field(None, description="One of that program's channels.")
    approver_id: uuid.UUID | None = Field(None, description="Who approves it once it is done.")
    done_when: str | None = Field(None, max_length=2000, description="What done means.")
    recurrence: Recurrence | None = Field(None, description="Repeats; null for a one-off.")
    depends_on_id: uuid.UUID | None = Field(None, description="Another Marketing task this one waits for.")
    link_type: Literal["event", "company"] | None = Field(None, description="What it is about, if anything.")
    link_id: uuid.UUID | None = None


@router.get("/programs", response_model=list[ProgramOption])
async def list_programs(session: DbSession, actor: CurrentActor) -> list[ProgramOption]:
    """The programs a Marketing task can be filed under: whatever an admin has set up, possibly none."""
    return [ProgramOption(value=o.value, label=o.label, channels=o.items or []) for o in await picklists.options(session, ENTITY, FIELD)]


async def _checked(session: DbSession, body: "MarketingTaskCreate | MarketingTaskChange", program: str | None, channel: str | None) -> None:
    """The program is on the list, the channel is one of that program's, and any approver and prerequisite exist."""
    options = {o.value: o for o in await picklists.options(session, ENTITY, FIELD)}
    if program is not None and program not in options:
        raise Unprocessable("That program isn't on the list.")
    if channel is not None:
        if program is None:
            raise Unprocessable("A channel belongs to a program: pick the program too.")
        if options[program].items and channel not in options[program].items:
            raise Unprocessable("That channel isn't one of the program's.")
    if body.approver_id is not None and await session.scalar(select(_users.c.id).where(_users.c.id == body.approver_id)) is None:
        raise NotFound("That approver doesn't exist.")
    if body.depends_on_id is not None and await session.scalar(select(tasks.c.id).where(tasks.c.id == body.depends_on_id, tasks.c.workspace == workspace.MARKETING)) is None:
        raise NotFound("That task doesn't exist in Marketing.")


@router.post("/marketing", response_model=TaskItem, status_code=201)
async def create_marketing_task(body: MarketingTaskCreate, session: DbSession, actor: CurrentActor) -> TaskItem:
    """A stand-alone Marketing task. Only made from the Marketing workspace."""
    if workspace.current(session) != workspace.MARKETING:
        raise Forbidden("Marketing tasks are made in the Marketing workspace.")
    if (body.link_type is None) != (body.link_id is None):
        raise Unprocessable("Say both what the task is about and which one, or neither.")
    title = body.title.strip()
    if not title:
        raise Unprocessable("A task needs a title.")
    await _checked(session, body, body.program, body.channel)
    if body.link_type:
        table_ = _events if body.link_type == "event" else _companies
        if await session.scalar(select(table_.c.id).where(table_.c.id == body.link_id)) is None:
            raise NotFound("That event or account doesn't exist.")
    task_id, now = uuid.uuid4(), utc_now_naive()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type=body.link_type or "marketing", entity_id=body.link_id or task_id, task_type="manual", title=title, description=(body.description or "").strip() or None,
        status="open", priority="medium", source="manual", due_at=_naive(body.due_at), assigned_to_id=body.assigned_to_id or actor.user_id, created_by_id=actor.user_id,
        program=body.program, channel=body.channel, approver_id=body.approver_id, done_when=(body.done_when or "").strip() or None, recurrence=body.recurrence,
        depends_on_id=body.depends_on_id, created_at=now, updated_at=now, workspace=workspace.MARKETING,
    ))  # fmt: skip
    await session.commit()
    return await _item(session, actor, task_id)


@router.patch("/marketing/{task_id}", response_model=TaskItem)
async def change_marketing_task(task_id: uuid.UUID, body: MarketingTaskChange, session: DbSession, actor: CurrentActor) -> TaskItem:
    """Change a Marketing task's plan fields: the owner, its creator or an admin may. Only the fields sent change; an empty value clears one."""
    row = (await session.execute(select(tasks.c.id, tasks.c.program, tasks.c.channel, tasks.c.assigned_to_id, tasks.c.created_by_id).where(tasks.c.id == task_id, tasks.c.workspace == workspace.MARKETING))).first()
    if row is None:
        raise NotFound("That Marketing task doesn't exist.")
    if not (actor.is_admin or actor.user_id in (row.assigned_to_id, row.created_by_id)):
        raise Forbidden("Only its owner, its creator or an admin can change it.")
    sent = body.model_dump(exclude_unset=True)
    program = sent["program"] if "program" in sent else row.program
    channel = sent["channel"] if "channel" in sent else (None if "program" in sent and sent["program"] != row.program else row.channel)
    await _checked(session, body, program if ("program" in sent or "channel" in sent) else None, channel if ("program" in sent or "channel" in sent) else None)
    values: dict = {k: (v.strip() or None if isinstance(v, str) else v) for k, v in sent.items() if k in ("title", "description", "done_when", "approver_id", "recurrence", "depends_on_id") or (k in ("assigned_to_id",) and v is not None)}
    if "title" in values and not values["title"]:
        raise Unprocessable("A task needs a title.")
    if "due_at" in sent:
        values["due_at"] = _naive(sent["due_at"])
    if "program" in sent or "channel" in sent:
        values.update(program=program, channel=channel)
    if values:
        await session.execute(update(tasks).where(tasks.c.id == task_id).values(**values, updated_at=utc_now_naive()))
        await session.commit()
    return await _item(session, actor, task_id)


def _naive(value: datetime | None) -> datetime | None:
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value is not None and value.tzinfo else value


async def _item(session: DbSession, actor, task_id: uuid.UUID) -> TaskItem:
    row = (await session.execute(repo.base_query().where(tasks.c.id == task_id))).one()
    return (await repo.to_items(session, actor, [row]))[0]
