"""A PROJECT slot: a one-off build whose template has people steps and NO agent step (for example Specify, Build, Test, Approval, Launch). It is not a draft: no piece, no agent, no Studio call, nothing spent.

The slot starts like any other (Plan's Started lane, lane Running) and its run's own step copy is walked one step at a time: the current step belongs to its person (My day shows one line for it), completing it opens the next, the
Approval step is done by its approver (or a marketing admin) and the Launch step takes a launch date. Completion is kept on the run's brief (``steps_done``, ``launch_on``): no migration.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences import run_steps
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep
from gtm.modules.marketing_plan.access import is_marketing_admin
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from gtm.platform.types import utc_now_naive


def is_project(run: Run) -> bool:
    return bool(isinstance(run.brief, dict) and run.brief.get("project"))


def start(run: Run) -> None:
    """Called when a slot with no agent step is triggered: it is a project, not a failed draft."""
    run.brief = {**(run.brief if isinstance(run.brief, dict) else {}), "project": True}
    run.agent_state, run.agent_message = None, None


def done_of(run: Run) -> list[dict[str, Any]]:
    return list((run.brief or {}).get("steps_done") or []) if isinstance(run.brief, dict) else []


async def steps_of(session: AsyncSession, run: Run) -> list[RunStep]:
    return [r for r in sorted((await run_steps.rows_of(session, [run.id])).get(run.id) or [], key=lambda r: r.position) if r.enabled]


def current(rows: list[RunStep], run: Run) -> tuple[int, RunStep | None]:
    """(how many steps are done, the current step or None when all are done)."""
    finished = {d.get("position") for d in done_of(run)}
    for i, row in enumerate(rows):
        if row.position not in finished:
            return i, row
    return len(rows), None


def who_of(row: RunStep) -> uuid.UUID | None:
    return (row.approver_id or row.user_id) if row.kind == "approve" else row.user_id


def label_of(row: RunStep) -> str:
    return row.label or {"approve": "Approval", "publish": "Launch"}.get(row.kind, row.kind.replace("_", " ").title())


def sentence(rows: list[RunStep], run: Run) -> str:
    n, row = current(rows, run)
    if row is None:
        launched = (run.brief or {}).get("launch_on")
        return f"Launched{f' on {launched}' if launched else ''}."
    return f"Step {n + 1} of {len(rows)}: {label_of(row)}"


async def complete(session: AsyncSession, run: Run, actor: Actor, launch_on: date | None, now: datetime | None = None) -> None:
    """Mark the current step done. Only its person (the approver for an approval) or a marketing admin; the Launch step needs a launch date."""
    rows = await steps_of(session, run)
    _, row = current(rows, run)
    if row is None:
        raise Conflict("This project has already launched.")
    if not (is_marketing_admin(actor) or actor.user_id == who_of(row)):
        raise Forbidden("Only the person this step is on, or a marketing admin, can mark it done.")
    if row.kind == "publish" and launch_on is None:
        raise Unprocessable("Pick the launch date.")
    brief = dict(run.brief if isinstance(run.brief, dict) else {})
    brief["steps_done"] = [*done_of(run), {"position": row.position, "by": str(actor.user_id), "at": (now or utc_now_naive()).isoformat()}]
    if row.kind == "publish":
        brief["launch_on"] = launch_on.isoformat() if launch_on else None
    run.brief = brief
    await session.flush()


async def annotate(session: AsyncSession, items: list[Any]) -> None:
    """Fill a project item's progress words and its current step's person (one query for the runs, one for their steps)."""
    from sqlalchemy import select

    ids = [i.run_id for i in items if getattr(i, "project", False)]
    if not ids:
        return
    from gtm.platform.identity import UserRecord

    runs = {r.id: r for r in (await session.scalars(select(Run).where(Run.id.in_(ids)))).all()}
    names: dict[uuid.UUID, str] = {}
    for item in items:
        run = runs.get(item.run_id) if item.project else None
        if run is None:
            continue
        rows = await steps_of(session, run)
        item.step_text = sentence(rows, run)
        _, row = current(rows, run)
        item.step_person_id, item.step_kind = (who_of(row), row.kind) if row is not None else (None, None)
        if item.step_person_id and item.step_person_id not in names:
            names[item.step_person_id] = (await session.scalar(select(UserRecord.name).where(UserRecord.id == item.step_person_id))) or ""
        if names.get(item.step_person_id):
            item.step_text = f"{item.step_text} ({names[item.step_person_id]})"
        item.note = item.step_text
