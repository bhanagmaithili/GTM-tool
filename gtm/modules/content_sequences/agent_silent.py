"""Where a new-flow agent run's failure is SAID, not only kept: the audit's silent exits (NEWFLOW-REFUSAL-AUDIT-22NOV). Each function writes the reason in plain words on the run and as a History line on the piece, so the piece page, My day and the approver see it. Nothing here sends, retries or spends."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import service
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.sourcing.models import StudioRunRecord

PENDING = ("queued", "waiting", "needs_attention", "failed")  # a run that did not reach 'drafted'


def say(session: AsyncSession, piece_id: Any, body: str, now: datetime) -> None:
    session.add(PieceEvent(piece_id=piece_id, kind="comment", by_id=None, body=body, created_at=now))


async def fallback(session: AsyncSession, seq: Any, run: Run, steps: list[Any], message: str, now: datetime) -> None:
    """The agent step is never lost: when the agent can't do it, the step becomes the ordinary Draft task for a person, and the reason is written on the piece's History (a channel type with no written contract had no other place for it)."""
    from gtm.modules.content_sequences import agent  # noqa: PLC0415 - agent imports this module

    step = agent.agent_step(steps)
    run.agent_state, run.agent_message = "failed", message
    if run.piece_id is not None:
        say(session, run.piece_id, f"Not drafted by the agent: {message.rstrip('.')}. A Draft task was made for a person.", now)
    if step is not None:
        await service.make_step_task(session, seq, run, step, run.period_start, now, note=message)


async def settle_failed_start(session: AsyncSession, studio: StudioRunRecord, now: datetime) -> None:
    """A content run whose Studio call was refused at build time, never started, or sat queued for a day ends ``failed`` on the Studio row only. Take it in the way an answer that failed is taken in (the run, the piece and the person's task all say why).
    A run already taken in (the spend-cap refusal does it itself) is left alone."""
    from gtm.modules.content_sequences import agent  # noqa: PLC0415

    if studio.ingested_at is not None or not (studio.request or {}).get("content_run_id"):
        return
    await agent.finish(session, studio, status="failed", output=None, error=studio.error or "The agent run did not start.", now=now)


async def no_run(session: AsyncSession, piece: Piece, now: datetime) -> None:
    """The approve hook found no run it may package for this piece: when its run is still waiting, failed or in Needs attention (a person wrote the draft after the agent failed), say so on the piece instead of returning in silence."""
    run = (await session.scalars(select(Run).where(Run.piece_id == piece.id, Run.agent_state.in_(PENDING)).order_by(Run.created_at.desc()).limit(1))).first()
    if run is not None:
        say(session, piece.id, f"Approved. Not packaged: the agent's run for this piece is '{run.agent_state}' ({(run.agent_message or 'no reason recorded').rstrip('.')}), so no package was made. Nothing was started.", now)


async def check_after_draft(session: AsyncSession, studio: StudioRunRecord, piece: Piece, run: Run, now: datetime) -> None:
    """A real v2 draft (a named agent, not the test agent) carries no check of its own, so the template's Check step must start by itself once the draft has landed: ONE Checker run on the new text, through the same gates as a person's Re-check (the checker's slot, the agent switch, the spend cap,
    one real run in flight). A refusal is said in the piece's History; a run that already has a verdict (the old pipeline answers with one), an empty draft and the stub start nothing. Never raises: a draft is never lost to its check."""
    from gtm.modules.content_sequences import recheck  # noqa: PLC0415 - recheck imports agent, which imports this module

    if (studio.request or {}).get("studio_agent") in (None, "stub (test)") or piece.check_verdict is not None or not (piece.body or "").strip():
        return
    try:
        async with session.begin_nested():
            reason = await recheck.why_not(session, piece, run, now)
            if reason is None:
                await recheck.start(session, piece, run, why="after_draft", now=now)
            elif reason not in (recheck.RUNNING, recheck.SAME, recheck.EMPTY, recheck.NOT_PIPELINE, recheck.stage_gate.STUB_NO_STAGE):
                say(session, piece.id, f"Not checked after the draft: {reason} A person can press Re-check.", now)
    except Exception:  # noqa: BLE001 - display only: the draft stays
        return
