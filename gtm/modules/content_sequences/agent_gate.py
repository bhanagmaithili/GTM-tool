"""Slice 0a: where the written agent contract (agent_contract.py) is applied to the pipeline draft call. Both checks do nothing unless the run's channel is on the new content flow (mp_channel.new_flow) AND has a written contract; every other run keeps exactly today's behaviour. Nothing here sends or spends.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences import agent_contract as contract
from gtm.modules.content_sequences import pipeline, run_steps
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.marketing_plan import channel_types


async def _contract_for(session: AsyncSession, seq: Sequence) -> contract.Contract | None:
    entry = channel_types.entry_of(seq.channel)
    found = contract.contract_for("draft", entry.type if entry else None)
    return found if found is not None and await run_steps.new_flow_on(session, seq) else None


async def pre_send(session: AsyncSession, seq: Sequence, run: Run, step: Step) -> str | None:
    """Before the Studio call is queued: the plain message naming a missing input (the run then waits, nothing is spent), or None."""
    if step.agent != "pipeline" or (found := await _contract_for(session, seq)) is None:
        return None
    fmt = pipeline.studio_format(seq.piece_kind)
    sketch = {"request": {"asset_type": fmt, "channel": seq.channel, "theme": run.theme, "notes": run.notes, "program": seq.program}, "format": fmt, "cluster": seq.program}
    gone = contract.missing_input(found, sketch)
    if not gone:
        return None
    run.agent_state, run.agent_message = "waiting", contract.pre_send_message(found, gone)
    return run.agent_message


async def build_gap(session: AsyncSession, seq: Sequence, payload: dict[str, Any]) -> str | None:
    """The safety net behind pre_send, on the payload that is about to go (a run queued before the rule, or a sequence edited since)."""
    found = await _contract_for(session, seq)
    gone = contract.missing_input(found, payload) if found is not None else []
    return contract.pre_send_message(found, gone) if found is not None and gone else None
