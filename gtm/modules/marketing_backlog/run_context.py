"""S2 joins (groups B and D): what the backlog and the content readers need to know about a run when the run may have NO sequence (a run made from a new-flow channel's setup, sequence_id NULL).

``context_of`` gives a run the same few facts a Sequence gave (id, name, channel, program, steps) so existing code that only read those keeps working. A run with a sequence is read exactly as before (the sequence and
run_steps.steps_for). A run without one gets its steps from M4's run_template.of_run; ``_from_resolver`` is the ONE place that does it, and answers None when the run does not name its channel (the caller skips it, never guesses). Nothing here sends, posts or starts a Studio run.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences import run_steps, run_template
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence


@dataclass(frozen=True)
class RunContext:
    """Duck-types the parts of a Sequence the backlog reads: id (None without a sequence), name, channel, program, status."""

    id: uuid.UUID | None
    name: str
    channel: str | None
    program: str | None
    status: str
    steps: list[Any] = field(default_factory=list)


async def _from_resolver(session: AsyncSession, run: Run) -> RunContext | None:
    """A run with no sequence (a slot made from a new-flow channel's template): its channel is the run's channel_key, its steps and settings come from M4's run_template.of_run.
    None when the run does not name its channel: the caller skips it, never guesses. The channel's own approval is channel_ready's job (slots are only made for an approved channel), so the status is approved."""
    if not run.channel_key:
        return None
    tpl = await run_template.of_run(session, run)
    return RunContext(id=None, name=run.channel_key, channel=run.channel_key, program=None, status="approved", steps=list(tpl.steps))


async def sequence_less_waiting(session: AsyncSession, channel_name: str) -> tuple[RunContext, Run] | None:
    """The oldest run with NO sequence and no theme yet that belongs to this plan channel (by the resolver's channel name), or None. Bounded: runs without a sequence are few."""
    from sqlalchemy import select  # noqa: PLC0415

    from gtm.modules.marketing_plan import program_match  # noqa: PLC0415

    wanted = program_match.channel_key(channel_name, loose=True)
    for run in (await session.scalars(select(Run).where(Run.sequence_id.is_(None), (Run.theme.is_(None)) | (Run.theme == "")).order_by(Run.period_start, Run.id))).all():
        ctx = await context_of(session, run)
        if ctx is not None and program_match.channel_key(ctx.channel, loose=True) == wanted:
            return ctx, run
    return None


async def context_of(session: AsyncSession, run: Run, seq: Sequence | None = None) -> RunContext | None:
    """The sequence's facts for a run that has one (unchanged from before), else the resolver's; None when neither can say."""
    if seq is None and run.sequence_id is not None:
        seq = await session.get(Sequence, run.sequence_id)
    if seq is not None:
        return RunContext(id=seq.id, name=seq.name, channel=seq.channel, program=seq.program, status=seq.status, steps=await run_steps.steps_for(session, seq.id, run))
    return await _from_resolver(session, run)
