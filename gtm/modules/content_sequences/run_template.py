"""One door from a run to the template it was made from (new content flow, slice 2, commit a).

Today every run points at a Sequence and, for a new-flow run, holds its own copy of the steps. ``of_run`` returns both in one place so a later change (a run with no Sequence, made from its channel's
setup) is made here and not at ~35 call sites. Until then it is a pure pass-through: the Sequence is ``session.get(Sequence, run.sequence_id)`` and the steps are ``run_steps.steps_for``, exactly what
each site read before, so every existing run resolves as it did. Reads only: it writes nothing, sends nothing, starts nothing. Imports of its siblings are lazy for the same load-order reason as run_steps.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step


@dataclass(frozen=True)
class ChannelSettings:
    """What a sequence holds today (owner, persona, motion, kind, rhythm), read from a new-flow channel's template for a run that has no sequence."""

    owner_id: uuid.UUID | None = None
    approver_ids: tuple[uuid.UUID, ...] = ()
    persona: str | None = None
    motion: str | None = None
    piece_kind: str | None = None
    rhythm: str | None = None
    interval_days: int | None = None


@dataclass(frozen=True)
class RunTemplate:
    """The sequence, the steps this run reads, and, for a run with no sequence, its channel's settings (None for every run that has a sequence). For a run with no sequence ``seq`` is an UNSAVED sequence-like record built from
    the channel template (content_plan/channel_sequence.py), so every call site that reads a Sequence works unchanged; None only when the channel or its template is gone."""

    seq: Sequence | None
    steps: list[Step]
    settings: ChannelSettings | None = None


async def of_run(session: AsyncSession, run: Run) -> RunTemplate:
    from gtm.modules.content_sequences import run_steps  # lazy: see run_steps.steps_for

    if run.sequence_id is None:  # a slot made from a channel's template: no sequence; its steps are its own copy, its settings are the channel's. Never an error
        from gtm.modules.content_plan import channel_flow  # lazy: content_plan imports this package

        own = (await run_steps.rows_of(session, [run.id])).get(run.id)
        settings = await channel_flow.settings_of(session, run.channel_key) if run.channel_key else None
        from gtm.modules.content_plan import channel_sequence  # lazy, same reason

        return RunTemplate(await channel_sequence.of_run(session, run), run_steps.effective([], own) if own else (await channel_flow.template_steps(session, run.channel_key or "") or []), settings)
    seq = await session.get(Sequence, run.sequence_id)
    return RunTemplate(seq, await run_steps.steps_for(session, run.sequence_id, run))


def channel_name(run: Run, seq: Sequence | None) -> str | None:
    """The channel a run belongs to: its sequence's, else the run's own channel key (the channel's normalised name, set on a slot made from a channel's template)."""
    return seq.channel if seq is not None else run.channel_key


def sequence_name(run: Run, seq: Sequence | None) -> str:
    return seq.name if seq is not None else ""


def same_channel_runs(run: Run):  # noqa: ANN201
    """SQL for the other runs that share this run's place: its sequence's, or (no sequence) its channel's. Never every no-sequence run of every channel."""
    return (Run.sequence_id == run.sequence_id) if run.sequence_id is not None else (Run.sequence_id.is_(None) & (Run.channel_key == run.channel_key))
