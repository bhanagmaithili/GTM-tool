"""GET /marketing/my-day/tasks/{id}/details: the Marketing task drawer's Details text in plain words (old stored descriptions too). Display only: the stored description is never changed, and the shared task endpoint is untouched."""
from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from gtm.modules.content.service import require_marketing
from gtm.modules.myday.marketing_words import plain_details, plain_title
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import NotFound

router = APIRouter()


class MyDayDetails(BaseModel):
    details: str | None = Field(description="The task's description without spec or section codes and the import's bookkeeping lines; null when nothing readable is left (the drawer then shows no Details text).")
    title: str = Field(description="The task's title as My day shows it (marketing_words.plain_title, the one function): the drawer header reads this, so the row and the drawer say the same words.")


@router.get("/tasks/{task_id}/details", response_model=MyDayDetails)
async def get_details(task_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MyDayDetails:
    """The plain Details text of a Marketing task."""
    require_marketing(actor)
    row = (await session.execute(select(tasks.c.description, tasks.c.title, tasks.c.workspace).where(tasks.c.id == task_id))).first()
    if row is None or row.workspace != workspace.MARKETING:
        raise NotFound("That task doesn't exist, or it was deleted.")
    return MyDayDetails(details=plain_details(row.description), title=plain_title(row.title))
