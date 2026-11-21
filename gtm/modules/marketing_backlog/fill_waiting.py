"""Pillar pages P1: accepting an idea fills a run that is already waiting for its theme.

A run is made when its period starts. With nothing Accepted at that time its "Give the theme" task is the only way in, and a later Accept did nothing for that run. Behind the switch below (OFF by default),
an Accept (and the daily sweep) gives each waiting run of the idea's channel the oldest Accepted idea as its theme, the same way a new run takes one (theme.take_next: Scheduled, with the run and the trail),
and closes the run's open "Give the theme" task. A run with a typed theme is never touched. Nothing here sends, posts or starts a Studio run: the agent starts in the daily sweep, once the theme is in.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences import run_steps
from gtm.modules.content_sequences import service as seq_service
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.marketing_backlog import theme
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.tasks.repo import tasks

SWITCH_KEY = "backlog_fills_waiting_runs"  # in the Marketing settings blob (no migration): {"on": bool}. OFF unless someone sets it.


async def switched_on(session: AsyncSession) -> bool:
    return bool(((await load_settings(session)).event_sweeps or {}).get(SWITCH_KEY, {}).get("on"))


async def _close_theme_task(session: AsyncSession, seq: Sequence, run: Run, now: datetime) -> None:
    for step in await run_steps.steps_for(session, seq.id, run):
        if step.kind == "theme_request":
            await session.execute(update(tasks).where(tasks.c.system_key == seq_service.task_key(run.id, step.id), tasks.c.status == "open").values(status="completed", completed_at=now, updated_at=now))


async def fill(session: AsyncSession, now: datetime, channel_id: uuid.UUID | None = None) -> int:
    """Give each waiting run (oldest period first) the next Accepted idea of its channel. With ``channel_id`` only that channel's runs are looked at. Returns how many runs were filled; the caller commits."""
    if not await switched_on(session):
        return 0
    filled = 0
    rows = (await session.execute(select(Run, Sequence).join(Sequence, Sequence.id == Run.sequence_id).where(Sequence.status == "approved", (Run.theme.is_(None)) | (Run.theme == "")).order_by(Run.period_start, Run.id))).all()
    for run, seq in rows:
        channel = await theme.channel_for(session, seq.channel, seq.program)
        if channel is None or (channel_id is not None and channel.id != channel_id):
            continue
        if not any(st.kind == "theme_request" for st in await run_steps.steps_for(session, seq.id, run)):
            continue  # only a run that asks a person for its theme is waiting
        if await theme.take_next(session, seq, run, now) is None:
            continue
        await _close_theme_task(session, seq, run, now)
        filled += 1
    return filled


async def fill_agent_runs(session: AsyncSession, now: datetime, channel_id: uuid.UUID | None = None) -> int:
    """A run whose pipeline agent is waiting for its theme takes the channel's top Accepted idea, the same way run creation does (so not behind the switch above), with or without a "Give the theme" step:
    when it has one, that task is closed, as when the person types a theme.
    A typed theme is never touched; a run whose agent failed or already drafted is left alone. With ``channel_id`` only that channel's runs are looked at (an Accept calls it so the theme is in at once; the paid
    draft still starts only in the daily sweep). Returns how many were filled; the caller commits."""
    from gtm.modules.content_sequences import agent  # lazy: agent imports this package's seams

    filled = 0
    rows = (await session.execute(select(Run, Sequence).join(Sequence, Sequence.id == Run.sequence_id).where(Sequence.status == "approved", Run.agent_state == "waiting", (Run.theme.is_(None)) | (Run.theme == "")).order_by(Run.period_start, Run.id))).all()
    for run, seq in rows:
        steps = await run_steps.steps_for(session, seq.id, run)
        if not agent.needs_theme(steps):
            continue  # a person drafts this one, or the sequence's agent researches its own topics
        if channel_id is not None:
            channel = await theme.channel_for(session, seq.channel, seq.program)
            if channel is None or channel.id != channel_id:
                continue
        if (taken := await theme.take_next(session, seq, run, now)) is not None:
            run.agent_message = f'The theme came from the backlog: "{taken.title}". The agent drafts in the next daily run, once its day has come.'  # replaces "Waiting for a theme"; start_draft overwrites it when it queues
            await _close_theme_task(session, seq, run, now)
            filled += 1
    return filled
