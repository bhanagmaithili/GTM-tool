"""Content > Plan: starting, repairing and restarting a new-flow slot's draft (split out of slots.py to keep it small; imports run one way: slots imports this module, never the reverse).

A slot with no sequence starts its draft at once (``begin_draft``), by the agent bound on its channel template. Whatever stops it is shown in words (``attention``), never swallowed; ``repair_steps`` re-derives a slot's
agent step keys from the template's pipeline key (idempotent) and ``restart_stuck`` is the sweep's safety net. Nothing here sends, posts or spends: the stub is free, a real agent keeps its switch, slot and pay gate."""
from __future__ import annotations

import logging
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import flag, schedule
from gtm.modules.content_sequences import agent, run_steps, run_template
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)

WAITING_NOTE = "Planned in Content > Plan: waiting for the agent. It drafts from the brief once the runner starts it."

CTA_OF = {"demo": "Book a demo", "guide": "Read the guide", "subscribe": "Subscribe", "none": "None"}  # the channel setup's Default call to action values -> the brief's labels


async def retime(session: AsyncSession, run: Run, hols: frozenset[date]) -> None:
    """Set each of the run's own step rows' offset_days from the publish date and the slot's open day (period_start): the date arithmetic is schedule.timing_offsets. A run with no timing keeps its offsets."""
    timing = (run.brief or {}).get("timing") if isinstance(run.brief, dict) else None
    rows = (await run_steps.rows_of(session, [run.id])).get(run.id) or []
    if not timing or not rows or run.publish_on is None:
        return
    for row, offset in zip(rows, schedule.timing_offsets(timing, run.publish_on, run.period_start, hols), strict=False):
        if offset is not None:
            row.offset_days = offset
    await session.flush()


async def fill_default_cta(session: AsyncSession, run: Run, channel: str) -> None:
    """The channel's Default call to action (Content template section) fills the brief's CTA when the brief has none; a CTA the owner typed is never overwritten. No default set: the brief keeps its own default ("Book a demo")."""
    row = await flag.channel_of(session, channel)
    chosen = CTA_OF.get((((row.setup or {}).get("sections") or {}).get("Content template") or {}).get("default_cta")) if row is not None else None
    brief = run.brief if isinstance(run.brief, dict) else {}
    if chosen and not brief.get("cta"):
        run.brief = {**brief, "cta": chosen}  # a new dict, so the JSONB change is saved
        await session.flush()


async def repair_steps(session: AsyncSession, run: Run) -> int:
    """Re-derive each agent step's slot key on a slot's own step copy: a copy made on an earlier revision holds the template's agent name (the stub's) or nothing, which the draft machinery cannot use. Idempotent; WHICH
    agent drafts is read from the channel template by agent_binding (the hard guard), so the key is always 'pipeline'. Returns how many rows it changed."""
    changed = 0
    for row in (await run_steps.rows_of(session, [run.id])).get(run.id) or []:
        if row.kind == "agent" and row.agent not in ("pipeline", "sequence_run"):
            row.agent = "pipeline"
            changed += 1
    if changed:
        await session.flush()
    return changed


async def attention(session: AsyncSession, run: Run, reason: str) -> None:
    """The slot says so in words: the run goes to Needs attention with the reason (Plan's lane, My day, the channel's Last problem). Never silent."""
    from gtm.modules.content_sequences import agent_gate  # lazy: keeps the worker's import order

    run.agent_state, run.agent_message = agent_gate.STATE, f"Needs attention: {reason.rstrip('.')}. Nothing was spent."
    await session.flush()


async def begin_draft(session: AsyncSession, run: Run, today: date, *, force: bool = False) -> None:
    """Start the draft of a triggered new-flow slot, by the same rules agent.start_due uses (its Starts gate, its theme), through agent.start_draft: the agent bound on the channel template drafts (the in-CRM stub needs no
    switch and spends nothing); a real Studio agent still needs the agent switch, its slot and the pay gate. Whatever stops it (no usable agent, no template, a refusal, ANY exception) puts the run in Needs attention
    with the reason: nothing is swallowed. Never touches an old sequence's run."""
    try:
        async with session.begin_nested():  # a failure rolls back its own partial writes, never the slot's trigger
            why = await try_draft(session, run, today, force)
    except Exception as exc:  # noqa: BLE001 - every failure must reach a person in words
        logger.exception("slot %s: the draft could not be started", run.id)
        await attention(session, run, f"the draft could not be started ({type(exc).__name__}: {str(exc)[:160]})")
        return
    if why and run.agent_state not in ("queued", "drafted", "packaged") and not (run.agent_state == "waiting" and run.agent_message == why):
        await attention(session, run, why)  # (a refusal the agent already stored on the run is shown as it said it)


async def try_draft(session: AsyncSession, run: Run, today: date, force: bool = False) -> str | None:
    """None when the draft started or is not due yet; else why it cannot start."""
    from gtm.modules.content_sequences.run_seq import seq_of  # lazy: keeps the worker's import order

    seq = await seq_of(session, run)
    if seq is None:
        return "this slot's channel has no saved template (or it is gone), so no agent is known"
    steps = await run_steps.steps_for(session, seq.id, run)
    step = agent.agent_step(steps)
    if step is None:
        return "this slot has no agent Draft step"
    if (not force and run.period_start + timedelta(days=step.offset_days) > today) or agent.theme_missing(steps, run):  # force (an admin's Run now) skips the step's own start day, nothing else
        return None  # its Starts day has not come, or the theme is not in: it waits, which is not a problem
    return await agent.start_draft(session, seq, run, steps, utc_now_naive())


async def restart_stuck(session: AsyncSession, today: date, on: set[str]) -> int:
    """The sweep's safety net for slots with no sequence that were triggered but whose draft never began (no agent state, or still waiting, and no piece): repair their step copies from the template and start the draft,
    or put them in Needs attention with the reason. Idempotent, app-run, no data job; a journal line per run. Returns how many it looked at."""
    rows = (await session.scalars(select(Run).where(Run.slot_state == "triggered", Run.sequence_id.is_(None), Run.piece_id.is_(None), (Run.agent_state.is_(None)) | (Run.agent_state == "waiting")).order_by(Run.period_start).limit(50))).all()
    seen = 0
    for run in rows:
        if flag.norm(run_template.channel_name(run, None)) not in on:
            continue
        if (run.brief or {}).get("project"):
            continue  # a project has no draft to restart
        seen += 1
        logger.info("slot sweep: restarting the draft of slot %s (state %s)", run.id, run.agent_state)
        await repair_steps(session, run)
        if agent.agent_step((await run_template.of_run(session, run)).steps) is None:
            await attention(session, run, "this slot has no agent Draft step, so nothing can draft it")
            continue
        if run.agent_state is None:
            run.agent_state, run.agent_message = "waiting", WAITING_NOTE
        await begin_draft(session, run, today)
    await session.flush()
    return seen
