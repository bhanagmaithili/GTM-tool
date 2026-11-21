"""Marketing My day: the 'Choose the theme' block of the task drawer. A sequence run that waits for its theme has a task (step kind theme_request); the sequence page's Take action opens it.

Three small endpoints serve the block, all under /content-sequences:
  GET  /theme-tasks/{task_id}            what the block shows (the channel's top 'Up next' ideas, rank 1 first, max 5); ``applies`` false for any other task
  POST /runs/{run_id}/theme-and-start    save the theme on the run, then queue the paid Studio draft through the SAME guard as /runs/{run_id}/draft, then close the task
  POST /runs/{run_id}/skip-period        skip this period with a reason: the task is dismissed and the reason is kept on the run and the task
The paid-run guard: theme-and-start refuses (422) unless ``confirm_paid`` is true, before anything is saved or queued. Nothing here starts a run when the task is only opened.
The task is found from its system_key (``content_run:<run>:<step>``), so tasks made before this block existed work without a data fix.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences import agent, run_steps, service
from gtm.modules.content_sequences.run_seq import require_seq, seq_of
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.content_sequences.theme_block_schemas import ThemeAndStart, ThemeIdea, ThemeTaskView, SkipPeriod
from gtm.modules.marketing_backlog import service as backlog_service
from gtm.modules.marketing_backlog import theme as backlog_theme
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.tasks.repo import comments, tasks
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="", tags=["content"])
MAX_IDEAS = 5
PAID_MESSAGE = "This starts a paid Studio run. Confirm it to choose this theme and start the draft."


def parse_key(key: str | None) -> tuple[uuid.UUID, uuid.UUID] | None:
    """``content_run:<run>:<step>`` -> (run id, step id); None for any other key."""
    parts = (key or "").split(":")
    if len(parts) != 3 or parts[0] != "content_run":
        return None
    try:
        return uuid.UUID(parts[1]), uuid.UUID(parts[2])
    except ValueError:
        return None


async def theme_task(session: AsyncSession, task_id: uuid.UUID):
    """(task row, run, sequence, step) when the task is a sequence run's theme_request task, else None."""
    task = (await session.execute(select(tasks).where(tasks.c.id == task_id))).first()
    ids = parse_key(task.system_key) if task is not None and task.source == service.TASK_SOURCE else None
    if ids is None:
        return None
    run, step = await session.get(Run, ids[0]), await session.get(Step, ids[1])
    if run is None or step is None or step.kind != "theme_request" or step.sequence_id != run.sequence_id:
        return None
    seq = await seq_of(session, run)
    return None if seq is None else (task, run, seq, step)


async def _open_theme_task(session: AsyncSession, run: Run) -> tuple | None:
    """The run's open theme task row, if it has one."""
    for step in await run_steps.steps_for(session, run.sequence_id, run):
        if step.kind == "theme_request":
            row = (await session.execute(select(tasks).where(tasks.c.system_key == service.task_key(run.id, step.id)))).first()
            if row is not None:
                return row, step
    return None


def may_act(actor: Actor, seq: Sequence, task) -> bool:
    """The people who may start the agent today (owner, creator, admin) and whoever the theme task is assigned to."""
    return service.may_edit(actor, seq) or (task is not None and task.assigned_to_id == actor.user_id)


async def ideas_for(session: AsyncSession, seq: Sequence) -> tuple[object | None, list[Item]]:
    """The channel's top 'Up next' ideas: Accepted, not waiting for approval, the oldest accepted first (the order the runner takes them in)."""
    channel = await backlog_theme.channel_for(session, seq.channel, seq.program)
    if channel is None:
        return None, []
    rows = await session.scalars(select(Item).where(Item.channel_id == channel.id, Item.status == "accepted", Item.awaiting_approval.is_(False)).order_by(Item.accepted_at, Item.id).limit(MAX_IDEAS))
    return channel, list(rows.all())


@router.get("/theme-tasks/{task_id}", response_model=ThemeTaskView)
async def get_theme_task(task_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ThemeTaskView:
    """What the Choose-the-theme block shows for this task. ``applies`` is false for every other task, so the drawer shows nothing extra. Read-only: opening the task never starts anything."""
    service.require_marketing(actor)
    found = await theme_task(session, task_id)
    if found is None:
        return ThemeTaskView(applies=False)
    task, run, seq, _ = found
    channel, ideas = await ideas_for(session, seq)
    name = channel.name if channel is not None else (seq.channel or "")
    why = await agent.unavailable(session, (agent.agent_step(await run_steps.steps_for(session, seq.id, run)) or Step(agent="pipeline")).agent or "pipeline")
    return ThemeTaskView(
        applies=True, task_open=task.status == "open", run_id=run.id, sequence_name=seq.name, channel_name=name, program=seq.program, period_start=run.period_start, current_theme=(run.theme or "").strip() or None,
        ideas=[ThemeIdea(id=i.id, title=i.title, why=i.why_now, rank=n) for n, i in enumerate(ideas, start=1)], backlog_path=f"/marketing/backlog?channel={quote(name)}", can_act=may_act(actor, seq, task),
        has_agent=agent.agent_step(await run_steps.steps_for(session, seq.id, run)) is not None, start_blocked=why,
    )  # fmt: skip


async def _chosen(session: AsyncSession, seq: Sequence, run: Run, body: ThemeAndStart, now: datetime) -> None:
    """Put the chosen theme on the run: a backlog idea (taken out of the queue for this run, with its notes), the person's own words, or the theme already on the run."""
    own = (body.own_theme or "").strip()
    if body.backlog_item_id is not None and own:
        raise Unprocessable("Choose one theme: an idea from the backlog or your own, not both.")
    if body.backlog_item_id is not None:
        channel, ideas = await ideas_for(session, seq)
        item = next((i for i in ideas if i.id == body.backlog_item_id), None) or (await session.scalar(select(Item).where(Item.id == body.backlog_item_id, Item.status == "accepted", Item.awaiting_approval.is_(False)).with_for_update()) if channel is not None else None)
        if item is None or channel is None or item.channel_id != channel.id:
            raise Unprocessable("That idea isn't in this channel's Up next any more. Pick another.")
        run.theme = item.title
        run.notes = f"{run.notes}\n\n{backlog_theme.notes_for(item)}" if (run.notes or "").strip() else backlog_theme.notes_for(item)
        item.status, item.sequence_id, item.run_id, item.piece_id, item.updated_at = "scheduled", seq.id, run.id, run.piece_id, now
        backlog_service.log(session, item, None, "scheduled", f"Taken as the theme of {seq.name} ({run.period_start.isoformat()}).", now)
        await backlog_service.refresh_todo(session, channel.id, now)
    elif own:
        run.theme = own[:2000]
        await backlog_theme.adopt(session, seq, run, now)  # in the words of an Accepted idea: that idea is the one used
    elif not (run.theme or "").strip():
        raise Unprocessable("Choose a theme first: pick an idea or write your own.")


@router.post("/runs/{run_id}/theme-and-start", response_model=ThemeTaskView)
async def theme_and_start(run_id: uuid.UUID, body: ThemeAndStart, session: DbSession, actor: CurrentActor) -> ThemeTaskView:
    """Save the theme and start the paid Studio draft, in one step, only with ``confirm_paid``. The draft starts through agent.start_draft, the same guard as POST /runs/{run_id}/draft (approved sequence,
    agent switched on, its slot ready, no second paid run); the theme task is closed once it is queued."""
    service.require_marketing(actor)
    run = await session.get(Run, run_id, with_for_update=True)  # one press, one paid run: a second press waits here, then finds the run queued
    if run is None:
        raise NotFound("That run doesn't exist.")
    seq = await require_seq(session, run)
    found = await _open_theme_task(session, run)
    service.need(may_act(actor, seq, found[0] if found else None), "Only its owner, its creator, an admin or whoever the theme task is assigned to can start the draft.")
    if not body.confirm_paid:
        raise Unprocessable(PAID_MESSAGE)  # the ask-first guard: nothing is saved or queued without it
    service.need_status(seq, "approved")
    now, steps = utc_now_naive(), await run_steps.steps_for(session, seq.id, run)
    if agent.agent_step(steps) is None:
        raise Conflict("This sequence has no agent Draft step, so there is no draft to start. Use the theme on the run page instead.")
    await _chosen(session, seq, run, body, now)
    why = await agent.start_draft(session, seq, run, steps, now)
    if why is not None:
        await session.commit()  # the theme stays on the run; no paid run was queued
        raise Conflict(why)
    if found is not None and found[0].status == "open":
        await session.execute(update(tasks).where(tasks.c.id == found[0].id, tasks.c.status == "open").values(status="completed", completed_at=now, updated_at=now))
    await session.commit()
    return await get_theme_task(found[0].id, session, actor) if found is not None else ThemeTaskView(applies=False, run_id=run.id)


@router.post("/runs/{run_id}/skip-period", response_model=ThemeTaskView)
async def skip_period(run_id: uuid.UUID, body: SkipPeriod, session: DbSession, actor: CurrentActor) -> ThemeTaskView:
    """'Skip this period': a reason is required; the theme task is dismissed and the reason is kept on the run's notes and as a note on the task. Nothing is started."""
    service.require_marketing(actor)
    run = await session.get(Run, run_id, with_for_update=True)
    if run is None:
        raise NotFound("That run doesn't exist.")
    seq = await require_seq(session, run)
    found = await _open_theme_task(session, run)
    service.need(may_act(actor, seq, found[0] if found else None), "Only its owner, its creator, an admin or whoever the theme task is assigned to can skip the period.")
    reason, now = body.reason.strip(), utc_now_naive()
    if len(reason) < 3:
        raise Unprocessable("Say why this period is skipped.")
    line = f"Skipped this period: {reason}"
    run.notes = f"{run.notes}\n\n{line}" if (run.notes or "").strip() else line
    if found is not None and found[0].status == "open":
        await session.execute(update(tasks).where(tasks.c.id == found[0].id, tasks.c.status == "open").values(status="dismissed", completed_at=now, updated_at=now))
        await session.execute(comments.insert().values(id=uuid.uuid4(), task_id=found[0].id, body=line, created_by_id=actor.user_id, created_at=now))
    await session.commit()
    return ThemeTaskView(applies=found is not None, run_id=run.id, task_open=False)
