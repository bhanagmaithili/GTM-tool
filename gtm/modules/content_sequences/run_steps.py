"""Flexible steps, slice 1 (Marketing Phase 1, track H): the steps of ONE run.

A run made on a channel whose new flow is ON gets its own copy of the sequence's steps (``ContentRunStepRecord``): its own order, on/off and label. ``effective`` is the ONLY join between the two
worlds: with no rows it returns the template steps untouched (the same list object), so every run made before this change, and every run on a channel that is still on the old flow, reads exactly what it
read before. "Done" is never stored: ``next_action.step_done`` still works it out, over this list, so a switched-off step is skipped by the page, Take action, My day and run completion alike.
Its tasks stay keyed on the TEMPLATE step id (content_run:<run>:<step_id>), so every other reader of that key is untouched. A switched-off step has no task and never starts an agent run. Nothing here sends, posts or starts a paid run.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.marketing_plan import target
from gtm.platform.errors import Conflict
from gtm.modules.tasks.repo import tasks


def slot_key_of(kind: str, agent: str | None) -> str | None:
    """The slot key an agent step runs on. A slot made before the template steps carried the key holds the template's own agent name ("stub (test)", a Studio agent) in its step copy; the draft machinery only knows
    the slot keys, so any other name on an agent step reads as the pipeline key. WHICH agent drafts is read from the channel template by agent_binding (the hard guard), never from this field."""
    return "pipeline" if kind == "agent" and agent and agent not in ("pipeline", "sequence_run") else agent


def effective(template: list[Step], rows: list[RunStep] | None) -> list[Step]:
    """The run's steps in its own order, switched-off ones left out. No rows: the template list itself (a no-op for an old run)."""
    if not rows:
        return template
    live = [r for r in sorted(rows, key=lambda r: r.position) if r.enabled]
    return [Step(id=r.step_id or r.id, sequence_id=template[0].sequence_id if template else None, position=i, kind=r.kind, label=r.label, user_id=r.user_id, offset_days=r.offset_days, channel=r.channel, approver_id=r.approver_id, agent=slot_key_of(r.kind, r.agent)) for i, r in enumerate(live)]


async def rows_of(session: AsyncSession, run_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[RunStep]]:
    out: dict[uuid.UUID, list[RunStep]] = {}
    if run_ids:
        for r in (await session.scalars(select(RunStep).where(RunStep.run_id.in_(run_ids)).order_by(RunStep.run_id, RunStep.position))).all():
            out.setdefault(r.run_id, []).append(r)
    return out


async def steps_for(session: AsyncSession, seq_id: uuid.UUID, run: Run | None) -> list[Step]:
    """The steps this run reads: its own copy when it has one, else the sequence's."""
    from gtm.modules.content_sequences import service  # lazy: content.service > next_step > piece_next > this module, and content_sequences.service imports content.service (an import cycle at load time)

    template = await service.steps_of(session, seq_id)
    if run is None:
        return template
    return effective(template, (await rows_of(session, [run.id])).get(run.id))


async def new_flow_on(session: AsyncSession, seq: Sequence) -> bool:
    """The sequence's channel has the new content flow ON (mp_channel.new_flow). Off for every channel until Raghav switches it on."""
    channel = await target.of_channel(session, seq.program, seq.channel)
    return bool(channel is not None and channel.new_flow)


async def snapshot(session: AsyncSession, run: Run, template: list[Step]) -> list[RunStep]:
    """Copy the template into the run, at the moment the run is made. Called only for a channel with the new flow ON."""
    rows = [RunStep(id=uuid.uuid4(), step_id=t.id, run_id=run.id, position=i, enabled=True, kind=t.kind, label=t.label, user_id=t.user_id, offset_days=t.offset_days, channel=t.channel, approver_id=t.approver_id, agent=t.agent) for i, t in enumerate(template)]
    session.add_all(rows)
    await session.flush()
    return rows


def check_change(rows: list[RunStep], order: list[uuid.UUID], enabled: dict[uuid.UUID, bool], done: set[uuid.UUID]) -> None:
    """The rules for a change: the same steps, once each; a step that is already done stays where it is and stays on."""
    if sorted(order) != sorted(r.id for r in rows):  # ids here are the run-step row ids
        raise Conflict("The change must list every step of this period once.")
    before = [r.id for r in sorted(rows, key=lambda r: r.position)]
    if any(i in done and (not enabled.get(i, True) or before.index(i) != order.index(i)) for i in order):
        raise Conflict("A step that is already done can't be moved or switched off.")


async def apply(session: AsyncSession, seq: Sequence, run: Run, rows: list[RunStep], order: list[uuid.UUID], enabled: dict[uuid.UUID, bool], labels: dict[uuid.UUID, str | None], period: date, now: datetime) -> None:
    """Save the new order, on/off and labels. A step switched OFF has its open task closed (never a send, never an agent run); one switched back ON gets its task back (the same task if it exists, else made once: it is keyed on run and step)."""
    from gtm.modules.content_sequences import service  # lazy: see steps_for

    by_id = {r.id: r for r in rows}
    for r in rows:  # two passes keep the unique (run, position) key from clashing mid-update
        r.position += 1000
    await session.flush()
    for i, rid in enumerate(order):
        r = by_id[rid]
        was, r.position, r.enabled = r.enabled, i, enabled.get(rid, True)
        if rid in labels:
            r.label = (labels[rid] or "").strip() or None
        key = service.task_key(run.id, r.step_id or r.id)
        if was and not r.enabled:
            await session.execute(update(tasks).where(tasks.c.system_key == key, tasks.c.status == "open").values(status="completed", completed_at=now, updated_at=now))
        elif r.enabled and not was:
            await session.execute(update(tasks).where(tasks.c.system_key == key, tasks.c.status == "completed").values(status="open", completed_at=None, updated_at=now))  # the task this switch closed comes back (a step that is done cannot have been switched off)
        if r.enabled and not was and r.kind in service.S1_KINDS and not (r.kind == "agent" and r.agent):  # an agent-drafted step makes no task of its own (as in the runner); the line above brought back one the agent's failure had made
            await service.make_step_task(session, seq, run, Step(id=r.step_id or r.id, sequence_id=seq.id, position=i, kind=r.kind, label=r.label, user_id=r.user_id, offset_days=r.offset_days, channel=r.channel, approver_id=r.approver_id, agent=r.agent), period, now)
    await session.flush()
