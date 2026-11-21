"""Slice 0: where the written agent contract (agent_contract.py) is applied to the pipeline draft call. Every function here does nothing (returns what it was given, or False/None) unless the run's channel is on the
new content flow (mp_channel.new_flow) AND has a written contract; every other run keeps exactly today's messages. Nothing here sends, retries or spends: a bad answer leaves ONE visible state, "Needs attention",
with Studio's own reason, and the Draft step as an ordinary task for a person (who may press Draft now themselves).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content_sequences import agent_contract as contract
from gtm.modules.content_sequences import pipeline, run_steps, service
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.marketing_plan import channel_types

STATE = "needs_attention"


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


async def post_check(session: AsyncSession, seq: Sequence, parsed: dict[str, Any] | None, found: list[dict[str, str]], notes: str | None, checked: Any, error: str | None) -> tuple[list[dict[str, str]], str | None, Any, str | None]:
    """After Studio's answer is read: (found, notes, checked, error) unchanged when it fits the contract; no draft and the reason in ``error`` when it does not."""
    rule = await _contract_for(session, seq)
    problem = contract.answer_problem(rule, parsed, found[0] if found else None, error) if rule is not None else None
    return ([], None, None, problem) if problem else (found, notes, checked, error)


async def needs_attention(session: AsyncSession, seq: Sequence, run: Run, steps: list[Step], why: str, now: datetime) -> bool:
    """A new-flow run whose draft did not come: the run, the piece and the person's Draft task all say "Needs attention: <reason>". True when this handled it; False leaves today's message to the caller."""
    step = next((st for st in steps if st.kind == "agent" and st.agent == "pipeline"), None)
    if step is None or await _contract_for(session, seq) is None:
        return False
    said = f"{contract.NEEDS_ATTENTION}: {why.rstrip('.')}. Nothing was retried or spent. A Draft task was made for a person; Draft now tries again."
    run.agent_state, run.agent_message = STATE, said
    await service.make_step_task(session, seq, run, step, run.period_start, now, note=said)
    if run.piece_id is not None:
        session.add(PieceEvent(piece_id=run.piece_id, kind="comment", by_id=None, body=said, created_at=now))
    return True
