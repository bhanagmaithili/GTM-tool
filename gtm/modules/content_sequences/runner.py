"""The daily runner for approved content sequences: one run per sequence per period, its step tasks, and a manual content piece. OFF until an admin turns it on.

It only ever makes Marketing tasks and a draft content piece for people to work on. It never posts, publishes or sends anything, and it is safe to run twice: a run
is unique per (sequence, period) and each step's task is keyed on the run and the step.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import site_fix
from gtm.modules.content_plan import flag as plan_flag
from gtm.modules.content_plan import slots as plan_slots
from gtm.modules.content_sequences import agent, backlog, measure_tasks, run_steps, service
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.marketing_backlog import fill_waiting
from gtm.modules.marketing_backlog import theme as backlog_theme
from gtm.modules.marketing_plan import target
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.types import utc_now_naive

SETTING_KEY = "content_sequences_runner_on"


async def runner_on(session: AsyncSession) -> bool:
    return bool(((await load_settings(session)).event_sweeps or {}).get(SETTING_KEY))


async def _make_run(session: AsyncSession, seq: Sequence, period: date, now: datetime) -> bool:
    """Make the run for this period; False when it already exists (the unique key makes a second sweep a no-op)."""
    last = await session.scalar(select(func.max(Run.period_start)).where(Run.sequence_id == seq.id))
    if not service.period_is_new(await service.cadence(session, seq), last, period):  # S2: this period already has its run (the dates only differ because the start date or the channel's target changed)
        return False
    steps = await service.steps_of(session, seq.id)
    run_id = uuid.uuid4()
    won = await session.execute(insert(Run).values(id=run_id, sequence_id=seq.id, period_start=period, created_at=now).on_conflict_do_nothing(constraint="uq_content_run_period").returning(Run.id))
    if won.scalar_one_or_none() is None:
        return False
    drafter = next((st.user_id for st in steps if st.kind == "agent" and st.user_id), None) or seq.owner_id
    run = await session.get(Run, run_id)
    if await run_steps.new_flow_on(session, seq):  # Phase 1 track H: a channel on the new flow gives the run its own copy of the steps (order, on/off, label); every other channel is exactly as before
        steps = run_steps.effective(steps, await run_steps.snapshot(session, run, steps))
    await backlog.theme_for(session, run, await target.of_channel(session, seq.program, seq.channel))  # an accepted backlog item (X-8) gives the run its theme; none until that exists
    step = agent.agent_step(steps)
    if step is not None or any(st.kind in ("review", "approve", "publish") for st in steps):
        await agent.ensure_piece(session, seq, run, drafter, now)
    taken = None
    if any(st.kind == "theme_request" for st in steps):  # X-8: the channel's next accepted idea is the theme; the person can still change it
        taken = await backlog_theme.take_next(session, seq, run, now) or await backlog_theme.scheduled_for(session, run)  # (theme_for above already took it when the seam found one)
    why = await agent.unavailable(session, step.agent) if step is not None else None
    if step is not None and why is None:
        run.agent_state, run.agent_message = "waiting", "Waiting for the agent: it drafts once the theme is in." if (run.theme or "").strip() else agent.WAIT_FOR_THEME
    elif step is not None:
        run.agent_message = why
    for st in steps:
        if st.kind not in service.S1_KINDS or (st is step and why is None):
            continue  # an agent-drafted step makes no task unless the agent fails (then the step becomes the Draft task)
        note = why if st is step else (f"The theme is pre-filled from the backlog: \"{taken.title}\". Change it here if you want a different one." if taken is not None and st.kind == "theme_request" else None)
        await service.make_step_task(session, seq, run, st, period, now, note=note)
    return True


async def sweep(session: AsyncSession, today: date) -> int:
    """Make the run for each approved sequence's latest started period. Returns how many runs were made; the caller's commit keeps them."""
    if not await runner_on(session):
        return 0
    now, made = utc_now_naive(), 0
    for seq in (await session.scalars(select(Sequence).where(Sequence.status == "approved"))).all():
        if await plan_flag.is_on(session, seq.channel):
            continue  # Content > Plan makes this channel's runs (slots) now; the old runner leaves it alone
        period = service.latest_period(await service.cadence(session, seq), today)  # the channel's Target output when it has one
        if period is None:
            continue
        made += await _make_run(session, seq, period, now)
    await fill_waiting.fill_agent_runs(session, now)  # an agent-drafted run with no theme step takes the top Accepted idea instead of drafting blind
    await fill_waiting.fill(session, now)  # Pillar pages P1 (OFF): a run still waiting for its theme takes the next Accepted idea
    await plan_slots.sweep(session, today, now)  # Content > Plan: slots ahead for new-flow channels, and the ones whose day has come set waiting (nothing is queued here)
    await agent.start_due(session, today, now)
    await backlog_theme.sync(session, now)  # X-8: a Scheduled idea whose piece is now posted becomes Done
    await backlog.check_low(session, now)  # 'Backlog running low' tasks (none until the backlog reports a count)
    await site_fix.sweep_closed(session)  # A4-3: a Website fix whose audit finding is fixed or dismissed is closed (kept, never published)
    await measure_tasks.make_measure_tasks(session, now)  # S3: the Measure task of each posted piece whose day has come (only its own task rows)
    await session.commit()
    return made
