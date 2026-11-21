"""A run's own copy of the steps (Phase 1 track H, flexible steps slice 1): read it, and change its order, on/off and labels. Marketing only; whoever may edit the sequence.

Only a run made on a channel with the new flow ON has a copy; any other run answers 409 and nothing about it changes. Switching a step off closes its open task; switching it on makes the task again.
Nothing here sends, posts or starts an agent run, and a step that is already done cannot be moved or switched off.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import next_action, run_steps, service
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.run_seq import require_seq
from gtm.modules.tasks.repo import tasks
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, NotFound
from gtm.platform.types import utc_now_naive

router = APIRouter()


class RunStepItem(BaseModel):
    id: uuid.UUID = Field(description="The run-step id (what a change refers to).")
    position: int
    kind: str
    label: str | None = None
    plain_label: str
    enabled: bool
    done: bool = False


class RunStepsRead(BaseModel):
    run_id: uuid.UUID
    editable: bool = Field(description="True only for a run that has its own copy of the steps.")
    steps: list[RunStepItem] = []


class RunStepChange(BaseModel):
    id: uuid.UUID
    enabled: bool = True
    label: str | None = Field(None, max_length=200, description="Left out: the label stays. Empty text: back to the standard name.")


class RunStepsChange(BaseModel):
    steps: list[RunStepChange] = Field(description="Every step of the period once, in the order wanted.")


async def _load(session: DbSession, actor: CurrentActor, run_id: uuid.UUID):
    service.require_marketing(actor)
    run = await session.get(Run, run_id)
    if run is None:
        raise NotFound("That run doesn't exist.")
    return run, await require_seq(session, run)


async def _done_ids(session: DbSession, seq, run: Run, rows) -> set[uuid.UUID]:
    """The run-step ids whose step the screens already count as done (worked out, never stored: next_action.step_done)."""
    template = await service.steps_of(session, seq.id)
    steps = run_steps.effective(template, rows)
    piece = await session.get(Piece, run.piece_id) if run.piece_id else None
    keys = {service.task_key(run.id, st.id): st for st in steps}
    open_tasks = {keys[k].id: next_action.OpenTask(tid, None, None) for tid, k in (await session.execute(select(tasks.c.id, tasks.c.system_key).where(tasks.c.status == "open", tasks.c.system_key.in_(list(keys))))).all()}
    facts = next_action.Facts(seq=seq, steps=steps, run=run, piece=piece, tasks=open_tasks, names={}, today=utc_now_naive().date())
    ok = {st.id for st in steps if next_action.step_done(st, facts) is True}
    return {r.id for r in rows if (r.step_id or r.id) in ok and r.enabled}


def _read(run: Run, rows, done: set[uuid.UUID]) -> RunStepsRead:
    return RunStepsRead(run_id=run.id, editable=bool(rows), steps=[
        RunStepItem(id=r.id, position=r.position, kind=r.kind, label=r.label, plain_label=r.label or next_action.plain_step(r), enabled=r.enabled, done=r.id in done) for r in sorted(rows, key=lambda r: r.position)])  # fmt: skip


@router.get("/runs/{run_id}/steps", response_model=RunStepsRead)
async def get_run_steps(run_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> RunStepsRead:
    """The run's own steps; ``editable`` is false (and the list empty) for a run made before its channel was on the new flow."""
    run, seq = await _load(session, actor, run_id)
    rows = (await run_steps.rows_of(session, [run.id])).get(run.id, [])
    return _read(run, rows, await _done_ids(session, seq, run, rows) if rows else set())


@router.put("/runs/{run_id}/steps", response_model=RunStepsRead)
async def change_run_steps(run_id: uuid.UUID, body: RunStepsChange, session: DbSession, actor: CurrentActor) -> RunStepsRead:
    """Reorder, switch on/off and relabel this period's steps. Its owner, creator or an admin."""
    run, seq = await _load(session, actor, run_id)
    service.need(service.may_edit(actor, seq), "Only its owner, its creator or an admin can change a period's steps.")
    rows = (await run_steps.rows_of(session, [run.id])).get(run.id, [])
    if not rows:
        raise Conflict("This period has no steps of its own: its channel is not on the new flow.")
    done = await _done_ids(session, seq, run, rows)
    order = [s.id for s in body.steps]
    run_steps.check_change(rows, order, {s.id: s.enabled for s in body.steps}, done)
    labels = {s.id: s.label for s in body.steps if "label" in s.model_fields_set}
    await run_steps.apply(session, seq, run, rows, order, {s.id: s.enabled for s in body.steps}, labels, run.period_start, utc_now_naive())
    await session.commit()
    rows = (await run_steps.rows_of(session, [run.id])).get(run.id, [])
    return _read(run, rows, await _done_ids(session, seq, run, rows))
