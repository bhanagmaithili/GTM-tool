"""One door from a run to the template it was made from (new content flow, slice 2, commit a).

Today every run points at a Sequence and, for a new-flow run, holds its own copy of the steps. ``of_run`` returns both in one place so a later change (a run with no Sequence, made from its channel's
setup) is made here and not at ~35 call sites. Until then it is a pure pass-through: the Sequence is ``session.get(Sequence, run.sequence_id)`` and the steps are ``run_steps.steps_for``, exactly what
each site read before, so every existing run resolves as it did. Reads only: it writes nothing, sends nothing, starts nothing. Imports of its siblings are lazy for the same load-order reason as run_steps.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step


@dataclass(frozen=True)
class RunTemplate:
    """The sequence (None only for a run with no sequence) and the steps this run reads."""

    seq: Sequence | None
    steps: list[Step]


async def of_run(session: AsyncSession, run: Run) -> RunTemplate:
    from gtm.modules.content_sequences import run_steps  # lazy: see run_steps.steps_for

    if run.sequence_id is None:  # no run has this yet (the column is still NOT NULL); callers get the run's own steps and no sequence, never an error
        return RunTemplate(None, run_steps.effective([], (await run_steps.rows_of(session, [run.id])).get(run.id)))
    seq = await session.get(Sequence, run.sequence_id)
    return RunTemplate(seq, await run_steps.steps_for(session, run.sequence_id, run))
