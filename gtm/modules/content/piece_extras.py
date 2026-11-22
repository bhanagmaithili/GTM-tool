"""Review & send extras for a list of pieces, read in batches: who makes an approved piece live, a failed Checker that was accepted (and why), the system's name for history lines and the My day task that waits on a theme.

Nothing here writes. The publisher is decided in ONE place, queues.publisher_expr / publisher_of; this module only asks it for many pieces at once.
"""
from __future__ import annotations

import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import check_rows, queues
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.schemas import AcceptedFail
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.marketing_backlog import run_context
from gtm.modules.tasks.repo import tasks
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

ACCEPTED = re.compile(r"^Accepted with (\d+) Checker fails?: (.*)$", re.S)
WHY = "Why accept the fail? Give the reason you are approving a draft the Checker failed."


def fail_count(piece: Piece) -> int:
    """How many Checks failed on the draft (at least one when the verdict is a fail)."""
    failed = sum(1 for row in check_rows.rows_of(piece.check_raw) if row.get("result") == "fail")
    return failed or (len(piece.check_issues or []) if piece.check_verdict == "fail" else 0) or (1 if piece.check_verdict == "fail" else 0)


def accepted_text(piece: Piece, reason: str | None) -> str | None:
    """The words stored in the approved event when a failed Checker is accepted; refuses an approval of a failed draft with no reason. None when the Checker did not fail."""
    if piece.check_verdict != "fail":
        return None
    why = (reason or "").strip()
    if not why:
        raise Unprocessable(WHY)
    n = fail_count(piece)
    return f"Accepted with {n} Checker fail{'s' if n != 1 else ''}: {why}"[:5000]


async def publishers(session: AsyncSession, pieces: list[Piece]) -> dict[uuid.UUID, uuid.UUID | None]:
    ids = [p.id for p in pieces if p.status == "approved"]
    if not ids:
        return {}
    return {i: who for i, who in (await session.execute(select(Piece.id, queues.publisher_expr()).where(Piece.id.in_(ids)))).all()}


async def accepted(session: AsyncSession, pieces: list[Piece]) -> dict[uuid.UUID, AcceptedFail]:
    """The latest accepted-fail line on each approved or posted piece: how many fails, the reason and who accepted."""
    ids = [p.id for p in pieces if p.status in ("approved", "posted")]
    out: dict[uuid.UUID, AcceptedFail] = {}
    if not ids:
        return out
    rows = (await session.scalars(select(Event).where(Event.piece_id.in_(ids), Event.body.like("Accepted with %")).order_by(Event.created_at, Event.id))).all()
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_({e.by_id for e in rows if e.by_id})))).all()} if rows else {}
    for e in rows:
        found = ACCEPTED.match(e.body or "")
        if found:
            who = people.get(e.by_id)
            out[e.piece_id] = AcceptedFail(count=int(found.group(1)), reason=found.group(2), by=PersonRef(id=who.id, name=who.name) if who else None)
    return out


async def run_of(session: AsyncSession, piece_id: uuid.UUID) -> Run | None:
    return (await session.scalars(select(Run).where((Run.piece_id == piece_id) | Run.agent_piece_ids.op("@>")(func.jsonb_build_array(str(piece_id)))).order_by(Run.created_at.desc()).limit(1))).first()


async def from_pipeline(session: AsyncSession, piece: Piece) -> bool:
    """The agent pipeline drafted this piece (a sequence run says so, as the Re-check rule reads it): only those get a Checker run."""
    return await session.scalar(select(Run.id).where(Run.piece_id == piece.id, Run.agent_state.in_(("drafted", "package_queued", "packaged", "package_failed"))).limit(1)) is not None


async def checker_applies(session: AsyncSession, piece: Piece) -> bool:
    """The Checker reads this draft before it goes for review ONLY when the channel really has one: the pipeline made the piece AND, on a new-flow channel, its template has an enabled review step whose agent action is checker and that names an agent (the stub counts where the draft agent is the stub). A new-flow channel with no checker step (Community answers, Reddit) goes straight to review, with no message and no Re-check. An old-flow channel keeps its own check."""
    if not await from_pipeline(session, piece):
        return False
    from gtm.modules.content_sequences import agent_binding  # noqa: PLC0415 - lazy: the sequences package imports this one
    from gtm.modules.content_sequences.run_seq import seq_of  # noqa: PLC0415

    run = await run_of(session, piece.id)
    seq = await seq_of(session, run) if run is not None else None
    if run is None or seq is None:
        return True
    bound = await agent_binding.for_stage(session, seq, run, "recheck")
    return not (bound is not None and bound.refusal == agent_binding.PICK)


async def theme_task_id(session: AsyncSession, piece: Piece) -> uuid.UUID | None:
    """The open My day task that waits for this piece's theme: the theme step's task of the run that made it. None when there is none."""
    run = await run_of(session, piece.id)
    if run is None:
        return None
    if run.sequence_id is not None:
        step_ids = [str(s) for s in (await session.scalars(select(Step.id).where(Step.sequence_id == run.sequence_id, Step.kind == "theme_request"))).all()]
    else:  # a run with no sequence (a new-flow channel's): its steps come from the run's own copy / M4's resolver
        ctx = await run_context.context_of(session, run)
        step_ids = [str(s.id) for s in (ctx.steps if ctx else []) if s.kind == "theme_request"]
    if not step_ids:
        return None
    return await session.scalar(select(tasks.c.id).where(tasks.c.system_key.in_([f"content_run:{run.id}:{s}" for s in step_ids]), tasks.c.status != "done").order_by(tasks.c.created_at.desc()).limit(1))


async def system_names(session: AsyncSession, piece_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """For history lines with no person: 'The Newsletter sequence' (the sequence of the run that made the piece), by piece."""
    out: dict[uuid.UUID, str] = {}
    for pid in piece_ids:
        run = await run_of(session, pid)
        seq = await session.get(Sequence, run.sequence_id) if run and run.sequence_id is not None else None
        out[pid] = f"The {seq.name} sequence" if seq else "The CRM"
    return out


async def user_names(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    return {u.id: u.name for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
