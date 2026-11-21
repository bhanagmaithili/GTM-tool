"""The sequence's next step for a PIECE: Review & send's second line and My day's piece row read it here, so they say what the Sequences page says.

It builds the same ``Facts`` the Sequences page builds (rows_api.py) for the run that made the piece and hands them to ``next_action.resolve``: there is no second rule. A piece with no run
has no answer (None), and its row keeps the plain status words. Read only; Marketing only.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import competitor, piece_extras
from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import next_action, run_steps
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.run_seq import seq_of
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.events.checklist import local_due_date, zone_for
from gtm.modules.tasks.repo import tasks
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

STARTED = "Started by the sequence "  # the first line of the history of a piece a sequence run made (agent.ensure_piece)


async def resolved(session: AsyncSession, piece: Piece, today: date | None = None, viewer_id: uuid.UUID | None = None, surface: str = "review_send") -> next_action.Resolved | None:
    """The sequence's resolved next step for the run that made this piece (with ``kind`` = the step's kind), or None when no run made it."""
    run = await piece_extras.run_of(session, piece.id)
    seq = await seq_of(session, run)
    if run is None or seq is None:
        return await _part_of(session, piece)
    steps = run_steps.effective(list((await session.scalars(select(Step).where(Step.sequence_id == seq.id).order_by(Step.position))).all()), (await run_steps.rows_of(session, [run.id])).get(run.id))  # a run with its own copy reads that
    keys = {f"content_run:{run.id}:{st.id}": st for st in steps}
    open_tasks: dict[uuid.UUID, next_action.OpenTask] = {}
    for tid, key, due, assignee in (await session.execute(select(tasks.c.id, tasks.c.system_key, tasks.c.due_at, tasks.c.assigned_to_id).where(tasks.c.status == "open", tasks.c.system_key.in_(list(keys))))).all():
        zone = await zone_for(session, assignee)
        open_tasks[keys[key].id] = next_action.OpenTask(tid, local_due_date(due, zone) if due else None, assignee)
    ids = {i for i in (seq.owner_id, piece.owner_id, piece.approver_id, piece.author_id, *[st.user_id for st in steps]) if i}
    names = {i: n for i, n in (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    day = today or utc_now_naive().date()
    rival_missing = piece.id not in await competitor.values(session, [piece])
    facts = next_action.Facts(seq=seq, steps=steps, run=run, piece=piece, tasks=open_tasks, names=names, today=day, rival_missing=rival_missing, checker_items=len(piece.check_issues or []) if piece.check_verdict in ("flag", "fail") else 0, viewer_id=viewer_id, surface=surface)
    out = next_action.resolve(facts)
    step = next((st for st in steps if st.position == out.position), None)
    return replace(out, kind=step.kind if step else None)


async def _part_of(session: AsyncSession, piece: Piece) -> next_action.Resolved | None:
    """No run found for this piece, but the sequence that started it said so in the piece's history ("Started by the sequence X"): a neutral line, never a made-up next step. None for a loose piece."""
    said = await session.scalar(select(PieceEvent.body).where(PieceEvent.piece_id == piece.id, PieceEvent.kind == "created", PieceEvent.body.like(f"{STARTED}%")).limit(1))
    name = said[len(STARTED):].strip() if said else ""
    return next_action.Resolved("on_track", "On track.", f"Part of the {name} sequence.", kind=next_action.PART_OF) if name else None


def waits_for_theme(out: next_action.Resolved | None) -> bool:
    """The run needs a theme before anything can be drafted: its theme step is the open one, or its agent step waits for a theme (the pipeline never drafts blind)."""
    return out is not None and (out.kind == "theme_request" or (out.kind == "agent" and out.state == "waiting" and out.sentence.startswith(next_action.THEME_WAIT)))


def _drafting(out: next_action.Resolved) -> bool:
    """The agent itself is on the draft (no person's task): it is queued, or the run has not started it yet."""
    return out.kind == "agent" and out.state == "on_track" and out.task_id is None and out.focus != "edit"  # a FAILED draft that left a piece also has no task id (Take action opens the piece, M-1), but nobody is drafting it


def one_line(out: next_action.Resolved) -> str:
    """The Sequences sentence on ONE line for a piece's own screens (Review & send row and drawer): the comparison page's long "add research notes" paragraph becomes one instruction, and nothing tells the
    person to "do it in Review and send" while they are there."""
    if out.sentence.startswith(next_action.RESEARCH_WAIT):
        return next_action.with_location(next_action.RESEARCH_LINE, "review_send")
    return re.sub(r"\s+in Review (?:and|&) send", "", out.sentence).rstrip(".").strip()


def empty_step(out: next_action.Resolved | None, who: Callable[[uuid.UUID | None], str], viewer_id: uuid.UUID) -> str:
    """The next step of an EMPTY draft, in words, from the resolved step: the ONE place Review & send's row line is worded (``who`` names a person; "you" for the viewer).
    "write the draft" only for a piece no run and no sequence knows."""
    if out is None:
        return "write the draft"
    if waits_for_theme(out):
        return "choose the theme" if out.who in (None, viewer_id) else f"{who(out.who)} chooses the theme"
    if _drafting(out):
        return "the agent drafts it"
    line = one_line(out)
    return line[0].lower() + line[1:]


def empty_note(out: next_action.Resolved | None) -> str:
    """The piece drawer's text for an empty draft, from the same resolved step: "No draft yet. Waiting for a theme." when the theme is what is missing."""
    if out is None:
        return "No draft yet. Write it here."
    if waits_for_theme(out):
        return f"No draft yet. {next_action.THEME_WAIT}."
    if _drafting(out):
        return "No draft yet. The agent is drafting it."
    return f"No draft yet. {one_line(out)}."
