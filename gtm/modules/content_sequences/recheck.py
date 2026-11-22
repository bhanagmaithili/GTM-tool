"""Re-checking a draft: one Studio Checker run on the piece's CURRENT text, started by a person (Re-check) or once when the author sends the draft for review after editing it. Display only: the verdict lands on the piece and in History, it never blocks a send or an approval.

Every run is a paid Studio call, so it is never started on its own except once per Send for review (Rakesh approved that), only when the text changed since the last check, never while one is queued or running, and never twice for the same text. It rides the existing pipeline slot and its switch, or on a new-flow channel the named Checker's own slot (marketing.agent.<name>): with the slot off nothing runs and the panel says so.

The keys Studio's 'recheck' stage reads are all here (STAGE, PIECE_KEYS, piece_input): changing them later is a one-line edit. The rest of the input is the pipeline call's own (brief, approved facts, sources, guidelines), built by agent.build.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import agent, agent_binding, checker, pipeline, plain_names, stage_gate
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences import run_template
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.types import utc_now_naive

STAGE = "recheck"
PIECE_KEYS = ("title", "body", "kind", "channel")  # what Studio's recheck stage reads under `piece`
OFF = "The Checker is switched off, so this draft was not re-checked."
RUNNING = "A check is already running. The new verdict will appear here when it lands."
SAME = "The Checker has already checked this exact text. Edit it first."
NOT_PIPELINE = "Only drafts the agent pipeline made can be re-checked."
EMPTY = "There is no draft text to check."
TIMED_OUT = "The check did not answer, try again."
NOT_READY = "The Checker is not ready to re-check yet, so this draft was not re-checked. The earlier check is still shown."
GIVE_UP = timedelta(minutes=10)  # Studio has no error edge for a recheck (a Checker error or timeout ends its run before the CRM post): one that gets no callback stops counting as running after this, so the button comes back
WHY = {"after_edit": "Re-checked after an edit", "before_review": "Re-checked before review", "after_draft": "Checked after the draft"}


def piece_input(piece: Piece) -> dict[str, Any]:
    """The piece as the Checker should read it now (anonymised names are scrubbed by build, like every other call)."""
    values = {"title": plain_names.plain(piece.title), "body": piece.body, "kind": piece.kind, "channel": plain_names.plain(piece.channel)}
    return {key: values[key] for key in PIECE_KEYS}


def stale(piece: Piece) -> bool:
    """Edited since the last check: only when the check was stamped with the text it was about."""
    kept = checker.checked_sha(piece.check_raw)
    return bool(piece.check_verdict) and kept is not None and kept != checker.body_sha(piece.body)  # a stamp with no verdict is "not checked", never "edited since the check"


def already_checked(piece: Piece) -> bool:
    """The Checker answered (a verdict) about exactly this text. A stamp WITHOUT a verdict is not a check: the piece shows "not run yet" and Re-check is allowed."""
    return bool(piece.check_verdict) and checker.checked_sha(piece.check_raw) == checker.body_sha(piece.body)


async def run_of(session: AsyncSession, piece: Piece) -> Run | None:
    """The sequence run whose pipeline drafted this piece (a piece nobody drafted that way has none)."""
    found = (await session.scalars(select(Run).where(Run.piece_id == piece.id, Run.agent_state.in_(("drafted", "package_queued", "packaged", "package_failed"))))).all()
    return found[0] if found else None


async def _runs(session: AsyncSession, piece: Piece) -> list[StudioRunRecord]:
    """Every re-check asked for this piece, newest first."""
    slots = or_(StudioRunRecord.job_slot == agent.PIPELINE_SLOT, StudioRunRecord.job_slot.like(f"{agent_binding.SLOT_PREFIX}%"))  # the old pipeline slot, or a named agent's own slot (marketing.agent.checker-short-formats): a re-check rides whichever the channel's checker step names
    found = (await session.scalars(select(StudioRunRecord).where(slots).order_by(StudioRunRecord.queued_at.desc()).limit(200))).all()
    return [r for r in found if (r.request or {}).get("stage") == STAGE and (r.request or {}).get("piece_id") == str(piece.id)]


async def running(session: AsyncSession, piece: Piece, now: datetime | None = None) -> bool:
    cutoff = (now or utc_now_naive()) - GIVE_UP
    return any(r.ended_at is None and r.queued_at > cutoff for r in await _runs(session, piece))


async def expire(session: AsyncSession, piece: Piece, now: datetime) -> None:
    """A re-check that got no answer for GIVE_UP: say so once in History (a write path calls this; a read only shows the note). A callback that still arrives later is taken in as usual and updates the verdict."""
    for run in await _runs(session, piece):
        if run.ended_at is None and run.queued_at <= now - GIVE_UP and not (run.request or {}).get("timed_out"):
            run.request = {**(run.request or {}), "timed_out": True}
            session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body=f"Re-check: {TIMED_OUT[0].lower()}{TIMED_OUT[1:]}", created_at=now))


async def why_not(session: AsyncSession, piece: Piece, run: Run | None, now: datetime | None = None) -> str | None:
    """Why a check can't start now, in plain words; None when it can."""
    if run is None:
        return NOT_PIPELINE
    step = agent.agent_step((await run_template.of_run(session, run)).steps)  # a run with no sequence reads its own copy of the steps, never an error
    if step is None or step.agent != "pipeline":
        return NOT_PIPELINE
    bound, refusal = await stage_gate.route(session, (await run_template.of_run(session, run)).seq, run, "recheck")  # a new-flow run: the stub has no Checker call, a real agent only through its own slot
    if bound is not None and (refusal or bound.stub):
        return refusal or stage_gate.STUB_NO_STAGE
    if bound is None and await agent.unavailable(session, "pipeline") is not None:
        return OFF
    if not (piece.body or "").strip():
        return EMPTY
    if await running(session, piece, now):
        return RUNNING
    if already_checked(piece):
        return SAME
    return None


async def start(session: AsyncSession, piece: Piece, run: Run, *, why: str, now: datetime) -> StudioRunRecord:
    """Queue ONE Checker run on the text as it is now. The caller has asked why_not first."""
    bound, _ = await stage_gate.route(session, (await run_template.of_run(session, run)).seq, run, "recheck")
    slot = await agent_binding.slot_of(session, bound, agent.PIPELINE_SLOT) if bound is not None else await session.get(StudioJobSlotRecord, agent.PIPELINE_SLOT)
    return agent._queue(session, run, agent="pipeline", stage=STAGE, now=now, extra={"piece_id": str(piece.id), "why": why, "body_sha": checker.body_sha(piece.body), **(bound.extra if bound else {})}, slot=slot)  # type: ignore[arg-type]


async def before_review(session: AsyncSession, piece: Piece, now: datetime) -> None:
    """Once, when the author sends an edited draft for review: re-check it if the text changed since the last check. Never raises and never blocks the send."""
    if not stale(piece):
        return
    try:
        async with session.begin_nested():
            await expire(session, piece, now)
            run = await run_of(session, piece)
            reason = await why_not(session, piece, run, now)
            if reason is None and run is not None:
                await start(session, piece, run, why="before_review", now=now)
            elif reason is not None and reason not in (RUNNING, SAME, EMPTY, NOT_PIPELINE, stage_gate.STUB_NO_STAGE):  # every other refusal is said on the piece (was: only OFF)
                session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body=f"Not re-checked before review: {reason}", created_at=now))
    except Exception:  # noqa: BLE001  (display only: the check never stops a send)
        return


async def notes(session: AsyncSession, piece: Piece, now: datetime | None = None) -> tuple[bool, str | None, bool]:
    """(a check is running, why a new one can't start, the last check got no answer in time) for the panel. A read only: the lock frees by the clock, so the panel stops saying 'Checking now' on its own."""
    now = now or utc_now_naive()
    run = await run_of(session, piece)
    if piece.check_verdict is None and piece.check_raw is None and run is None:
        return False, None, False
    runs = await _runs(session, piece)
    live = any(r.ended_at is None and r.queued_at > now - GIVE_UP for r in runs)
    lapsed = not live and any(r.ended_at is None and r.queued_at <= now - GIVE_UP and (piece.check_at is None or piece.check_at < r.queued_at) for r in runs)
    return live, await why_not(session, piece, run, now), lapsed


async def finish_recheck(session: AsyncSession, studio: StudioRunRecord, *, status: str, output: Any, error: str | None, now: datetime, partial: bool = False) -> None:
    """Take in the Checker's new answer onto the same piece, once; a failure leaves the earlier check as it was and says so in History."""
    request = studio.request or {}
    piece = await session.get(Piece, uuid.UUID(str(request["piece_id"]))) if request.get("piece_id") else None
    if piece is None:
        return
    label = WHY.get(str(request.get("why")), WHY["after_edit"])
    parsed = pipeline.answer(output) if status == "succeeded" else None
    problem = error or (pipeline.failure(parsed) if parsed is not None else None) or ("the Checker only partly finished" if partial else None)
    checked = (checker.parse(parsed) or checker.parse({"check": parsed})) if parsed is not None and problem is None and status == "succeeded" else None  # Studio's answer carries the full Checker object under `check`, and the same verdict and checks at its top level
    if checked is None:
        said = f"{label} did not finish: {problem.rstrip('.')}. The earlier check is still shown." if problem else NOT_READY  # the real reason (cap, busy, timeout, partial, error); NOT_READY only when Studio gave none
    else:
        checker.apply(piece, checked, now, sha=request.get("body_sha"))
        said = f"{label}. {checker.short_line(parsed)}".strip()
    session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body=said, created_at=now))
    piece.updated_at = now
