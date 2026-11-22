"""One gate for every stage AFTER the draft of a NEW-FLOW run (package, package again, re-check, redraft).

The draft already goes through ``agent_binding`` (the agent chosen on the channel template: the in-CRM stub, a real Studio agent, or none). The later stages used to queue straight onto the OLD content pipeline slot, so approving a
stub-drafted piece made a real Studio call. They now ask here first: a run whose channel is on the new flow NEVER touches the old pipeline or sequence-agent slot at any stage.
  * stub  -> answered inside the CRM (a local package; no re-check or redraft call), no Studio, no cost;
  * a real agent -> only through its own slot, the agent switch and the spend rules (agent_binding's refusal), never the old slot;
  * none named -> the guard's refusal text.
``route`` returns (None, None) for an old-flow run, which keeps today's path untouched.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import agent_binding, package_state
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence

OLD_SLOTS = ("marketing.content_pipeline", "marketing.content_sequence_run")
STUB_NO_STAGE = "The stub agent (test) answers the draft and the package inside the CRM; it has no re-check or redraft."


async def route(session: AsyncSession, seq: Sequence | None, run: Run, stage: str = "draft") -> tuple[agent_binding.Binding | None, str | None]:
    """(binding, refusal) for a new-flow run at this stage (draft, redraft, recheck, package): the binding is None for an old-flow run. A refusal says in words why this stage cannot start; the stub never refuses."""
    if seq is None:
        return (agent_binding.Binding(name="", slot_key=None, refusal=agent_binding.PICK), agent_binding.PICK) if run.sequence_id is None and run.channel_key else (None, None)
    bound = await agent_binding.resolve(session, seq, run) if stage == "draft" else await agent_binding.for_stage(session, seq, run, stage)  # S3: each later stage uses the agent its template step names (checker, package)
    if bound is None:
        return None, None
    if bound.refusal:
        return bound, bound.refusal
    if bound.stub:
        return bound, None
    return bound, await agent_binding.why_not(session, "pipeline", bound, run)


async def stub_package(session: AsyncSession, run: Run, piece: Piece, now: datetime, extra: dict[str, Any] | None = None) -> None:
    """The stub packages the approved piece locally: nothing is queued, posted or sent, and the piece stays approved and ready to make live."""
    run.package = {"stub": True, "title": piece.title, "channel": piece.channel, "kind": piece.kind, "note": "Packaged locally by the stub agent (test). Nothing was posted or sent.", **(extra or {})}
    run.agent_state, run.agent_run_id = "packaged", None
    run.agent_message = "Approved. Packaged locally by the stub agent (test): no Studio call, no cost. Nothing is posted or sent."
    session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body="The stub agent (test) packaged this piece after approval. Nothing was posted or sent.", created_at=now))


async def package_new_flow(session: AsyncSession, seq: Sequence | None, run: Run, piece: Piece, now: datetime, default_slot: str) -> bool:
    """The approve hook's package stage for a new-flow run. False for an old-flow run (the caller keeps its own path)."""
    from gtm.modules.content_sequences import agent  # lazy: agent imports this module

    bound, refusal = await route(session, seq, run, "package")
    if bound is None:
        return False
    if refusal and await package_state.posted_by_hand(session, piece.channel):
        return True  # a posted-by-hand channel (no packager in its plan) has no package stage: nothing is said, on the run or in History
    if refusal:
        run.agent_message = f"Approved. Not packaged: {refusal}"
        session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body=run.agent_message, created_at=now))  # said in the piece's History too, never only on the run
    elif bound.stub:
        await stub_package(session, run, piece, now)
    elif (slot := await agent_binding.slot_of(session, bound, default_slot)) is None:
        run.agent_message = f"Approved. Not packaged: {no_slot(bound)}"
        session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body=run.agent_message, created_at=now))
    else:
        studio = agent._queue(session, run, agent="pipeline", stage="package", now=now, extra={"piece_id": str(piece.id), **bound.extra}, slot=slot)  # type: ignore[arg-type]
        run.agent_state, run.agent_run_id, run.agent_message = "package_queued", studio.id, "Approved. The agent chosen on this channel is packaging it. Nothing is posted or sent."
    return True


async def skipped(session: AsyncSession, run: Run, piece: Piece, now: datetime, why: str, *, when: bool = True) -> bool:
    """The approve hook did not package the piece: say why on the run and in the piece's History (never silently). Returns ``when`` so a caller can use it in a condition."""
    if when:
        run.agent_message = f"Approved. Not packaged: {why}"
        session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body=run.agent_message, created_at=now))
    return when


def drafted_by(studio: Any, labels: dict[str, str]) -> tuple[str, str]:
    """(who, where) for the History line of a draft: the stub agent drafts inside the CRM, never in Studio; every other agent keeps today's wording."""
    if studio.job_slot == f"{agent_binding.SLOT_PREFIX}stub":
        return "the stub agent (test)", "inside the CRM (no Studio call)"
    return labels[(studio.request or {}).get("agent") or "pipeline"], f"in Studio (run {str(studio.id)[:8]})"


def no_slot(bound: agent_binding.Binding) -> str:
    """The plain reason when a named real agent has no usable Studio slot row (never an exception, nothing queued)."""
    return f"The Studio agent '{bound.name}' chosen on this channel isn't set up yet, so this step is for a person."


def guard(run: Run, slot_key: str) -> None:
    """A last line of defence in agent._queue: a channel-keyed (new-flow) run is never queued on the old pipeline or sequence-agent slot."""
    if run.sequence_id is None and slot_key in OLD_SLOTS:
        raise RuntimeError("a new-flow run is never queued on the old content pipeline slot")
