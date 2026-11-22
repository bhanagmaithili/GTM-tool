"""Package again: one paid Studio package run for a run whose package step failed, on the piece that is still approved.

Only the package stage re-runs (never the draft), and the approved piece is not changed. One press makes one paid run: the run goes to "package_queued" at once, so a second press is
refused. The result lands the way a first package does (packaged, or package_failed again). Nothing here posts, publishes or sends.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import package_state, agent, agent_binding, stage_gate
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.sourcing.models import StudioJobSlotRecord


async def start(session: AsyncSession, seq: Sequence, run: Run, steps: list[Step], now: datetime) -> str | None:
    """Queue the package call again. Returns why it couldn't, in plain words (nothing is changed then), or None once queued."""
    if await package_state.posted_by_hand(session, seq.channel, run):
        return "This channel is posted by hand: it has no packaging step, so there is nothing to package."
    step = agent.agent_step(steps)
    if step is None or step.agent != "pipeline":
        return "Package again is for pages the content pipeline drafted; this sequence has no pipeline Draft step."
    if run.agent_state == "package_queued":
        return "The pipeline is packaging this piece right now. Wait for it to land."
    piece = await session.get(Piece, run.piece_id) if run.piece_id else None
    unpackaged = run.agent_state in ("drafted", None) and not run.package and piece is not None and piece.status == "approved"  # approved but never packaged: this makes the package (new-flow channels only, below)
    if not package_state.not_packaged(run) and not unpackaged:  # a failed package, a stage refused before it started, or an approved piece nobody packaged
        return "Only a run whose packaging failed can be packaged again."
    if piece is None or piece.status != "approved":
        return "Only an approved piece is packaged. This piece is not approved."
    bound, refusal = await stage_gate.route(session, seq, run, "package")  # a new-flow run never uses the old pipeline slot
    if bound is not None and refusal:
        return refusal
    if bound is None and not package_state.not_packaged(run):  # (a failed or refused package may be retried by a person on an old-flow run too; a piece nobody packaged is new-flow only)
        return "Only a new-flow channel's approved piece can be packaged from here."  # never the old pipeline slot for a piece nobody packaged
    if bound is not None and bound.stub:
        await stage_gate.stub_package(session, run, piece, now, {"package_again": True})
        return None
    if bound is None and (why := await agent.unavailable(session, "pipeline")) is not None:
        return why
    slot = await agent_binding.slot_of(session, bound, agent.PIPELINE_SLOT) if bound is not None else await session.get(StudioJobSlotRecord, agent.PIPELINE_SLOT)
    if slot is None:  # a named agent with no slot row: a plain refusal, never an exception
        return stage_gate.no_slot(bound) if bound is not None else "The agent's Studio slot is not set up."
    studio = agent._queue(session, run, agent="pipeline", stage="package", now=now, extra={"piece_id": str(piece.id), "package_again": True, **(bound.extra if bound else {})}, slot=slot)  # type: ignore[arg-type]
    run.agent_state, run.agent_run_id = "package_queued", studio.id
    run.agent_message = "Packaging again with the content pipeline in Studio (a second paid run). The approved piece is not changed. Nothing is posted or sent."
    session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body="Packaging was started again (a paid Studio run). The approved piece is not changed.", created_at=now))
    return None
