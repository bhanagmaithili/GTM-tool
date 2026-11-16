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
from sqlalchemy import column, select, table
from sqlalchemy.dialects.postgresql import UUID

from gtm.modules.tasks import repo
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
    description="The programs Marketing's own tasks are filed under (a campaign, a motion). The Marketing task form offers this list once it has options.",
    values_from_label=True,
))  # fmt: skip
_events = table("events", column("id", UUID))
_companies = table("companies", column("id", UUID))


class ProgramOption(BaseModel):
    value: str
    label: str


class MarketingTaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    description: str | None = Field(None, max_length=5000)
    due_at: datetime | None = None
    assigned_to_id: uuid.UUID | None = Field(None, description="The owner; you, when left out.")
    program: str | None = Field(None, description="One of the values of GET /tasks/programs.")
    link_type: Literal["event", "company"] | None = Field(None, description="What it is about, if anything.")
    link_id: uuid.UUID | None = None


@router.get("/programs", response_model=list[ProgramOption])
async def list_programs(session: DbSession, actor: CurrentActor) -> list[ProgramOption]:
    """The programs a Marketing task can be filed under: whatever an admin has set up, possibly none."""
    return [ProgramOption(value=o.value, label=o.label) for o in await picklists.options(session, ENTITY, FIELD)]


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
    if body.program is not None and body.program not in {o.value for o in await picklists.options(session, ENTITY, FIELD)}:
        raise Unprocessable("That program isn't on the list.")
    if body.link_type:
        found = await session.scalar(select((_events if body.link_type == "event" else _companies).c.id).where((_events if body.link_type == "event" else _companies).c.id == body.link_id))
        if found is None:
            raise NotFound("That event or account doesn't exist.")
    task_id, now = uuid.uuid4(), utc_now_naive()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type=body.link_type or "marketing", entity_id=body.link_id or task_id, task_type="manual", title=title, description=(body.description or "").strip() or None,
        status="open", priority="medium", source="manual", due_at=body.due_at.astimezone(timezone.utc).replace(tzinfo=None) if body.due_at and body.due_at.tzinfo else body.due_at, assigned_to_id=body.assigned_to_id or actor.user_id, created_by_id=actor.user_id,
        action_payload={"program": body.program} if body.program else None, created_at=now, updated_at=now, workspace=workspace.MARKETING,
    ))  # fmt: skip
    await session.commit()
    row = (await session.execute(repo.base_query().where(tasks.c.id == task_id))).one()
    return (await repo.to_items(session, actor, [row]))[0]
