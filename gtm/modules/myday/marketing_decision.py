"""A decision task in the Marketing task drawer: read what is asked, and record the answer.

A decision task carries ``action_payload.decision = {question, options[], place?: {url, label}}``. Recording stores ``action_payload.decision_result = {option, note, by, by_name, at}`` on the task, closes it,
and leaves a note on the task ("Decision recorded: ...") which is what the asking agent reads: no producer is wired yet, so nothing else is told. Existing decision tasks with no payload
are recognised (by their words) and listed as ``is_decision`` with no options: they can only be closed with Mark done, which asks "No decision recorded. Close anyway?".
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import insert, select, update

from gtm.modules.content.service import require_marketing
from gtm.modules.myday.marketing_words import decision_of, is_decision_row
from gtm.modules.tasks import flow
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import LEADER_ROLES
from gtm.platform.types import utc_now_naive

router = APIRouter()


class MyDayDecisionRecord(BaseModel):
    option: str
    note: str | None = None
    by_name: str | None = None
    at: str


class MyDayDecisionView(BaseModel):
    is_decision: bool = Field(description="True for a decision task, with or without options.")
    question: str | None = None
    options: list[str] = Field(default_factory=list, description="Empty for an existing decision task that carries no payload.")
    place_url: str | None = Field(None, description="Where the decision belongs (an in-app path), when the payload names it.")
    place_label: str | None = None
    decided: MyDayDecisionRecord | None = None


class MyDayDecisionBody(BaseModel):
    option: str = Field(min_length=1, max_length=300)
    note: str | None = Field(None, max_length=2000)


async def _row(session, task_id: uuid.UUID):  # noqa: ANN001
    row = (await session.execute(select(tasks).where(tasks.c.id == task_id))).first()
    if row is None or row.workspace != workspace.MARKETING:
        raise NotFound("That task doesn't exist, or it was deleted.")
    return row


def _view(row) -> MyDayDecisionView:  # noqa: ANN001
    payload = row.action_payload if isinstance(row.action_payload, dict) else {}
    ask, done = decision_of(payload), payload.get("decision_result")
    if ask is None:
        return MyDayDecisionView(is_decision=is_decision_row(row.title, row.system_key, payload), decided=MyDayDecisionRecord(**done) if isinstance(done, dict) else None)
    place = ask.get("place") if isinstance(ask.get("place"), dict) else {}
    url = place.get("url")
    return MyDayDecisionView(is_decision=True, question=str(ask.get("question") or "") or None, options=[str(o.get("label") if isinstance(o, dict) else o) for o in ask["options"]],
                        place_url=url if isinstance(url, str) and url.startswith("/") else None, place_label=place.get("label") if isinstance(place.get("label"), str) else None,
                        decided=MyDayDecisionRecord(**done) if isinstance(done, dict) else None)


@router.get("/tasks/{task_id}/decision", response_model=MyDayDecisionView)
async def get_decision(task_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MyDayDecisionView:
    """What the task asks (question, options, where it belongs) and the answer, if one was recorded."""
    require_marketing(actor)
    return _view(await _row(session, task_id))


@router.post("/tasks/{task_id}/decision", response_model=MyDayDecisionView)
async def record_decision(task_id: uuid.UUID, body: MyDayDecisionBody, session: DbSession, actor: CurrentActor) -> MyDayDecisionView:
    """Store the choice and the note on the task, close it, and leave a note the asking agent can read."""
    require_marketing(actor)
    row = await _row(session, task_id)
    if not (actor.is_admin or actor.role in LEADER_ROLES or actor.user_id in (row.assigned_to_id, row.approver_id)):
        raise Forbidden("Only the person this task is assigned to can record the decision.")
    view = _view(row)
    if not view.options:
        raise Unprocessable("This task has no options to choose from. Close it with Mark done.")
    if view.decided is not None:
        raise Unprocessable("A decision is already recorded on this task.")
    if body.option not in view.options:
        raise Unprocessable("Choose one of the options listed.")
    now = utc_now_naive()
    note = (body.note or "").strip() or None
    done = {"option": body.option, "note": note, "by": str(actor.user_id), "by_name": getattr(actor, "name", None), "at": now.isoformat()}
    status = flow.gate(row, "completed", actor.user_id)
    await session.execute(update(tasks).where(tasks.c.id == task_id).values(
        action_payload={**(row.action_payload or {}), "decision_result": done}, status=status, completed_at=now if status == "completed" else None, updated_at=now))
    await session.execute(insert(flow._comments).values(id=uuid.uuid4(), task_id=task_id, body=f"Decision recorded: {body.option}." + (f" {note}" if note else ""), created_by_id=actor.user_id, created_at=now))
    await session.commit()
    return _view(await _row(session, task_id))
