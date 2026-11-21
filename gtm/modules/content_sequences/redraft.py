"""Redraft this period: a second, paid pipeline draft for a run the agent already drafted, replacing the draft in the SAME piece.

Only while the piece is still a draft with its author (never in review, approved or posted: it is already with someone, so a second run must not overwrite it). One press makes one paid
run: the run goes to "queued" at once, so a second press is refused. The old draft is kept in the piece's History. If the piece moves on while the redraft runs, the new text is kept in
History instead of being applied. Nothing here posts, publishes or sends.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import agent, agent_binding, brief_inputs, checker, research_inputs, stage_gate
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord

PREVIOUS = "The previous draft, kept here because the piece was redrafted:"
LOCKED = "This piece is already {where}, so it is with someone else. A second draft must not overwrite it: ask for changes first (it comes back to its author as a draft), then redraft."
REDRAFTABLE = ("draft", "sent_back")  # the same set the author may edit in (content.service.EDITABLE): a piece sent back for changes can be redrafted too
WHERE = {"in_review": "in review", "approved": "approved", "posted": "posted", "sent_back": "sent back for changes"}


def is_redraft(studio: StudioRunRecord) -> bool:
    return bool((studio.request or {}).get("redraft"))


async def start(session: AsyncSession, seq: Sequence, run: Run, steps: list[Step], now: datetime) -> str | None:
    """Queue the second call. Returns why it couldn't, in plain words (nothing is changed then), or None once queued."""
    step = agent.agent_step(steps)
    if step is None or step.agent != "pipeline":
        return "Redraft is for pages the content pipeline drafted; this sequence has no pipeline Draft step."
    piece = await session.get(Piece, run.piece_id) if run.piece_id else None
    if run.agent_state == "queued":
        return "The agent is drafting this period right now. Wait for the draft to land before redrafting."
    if len(run.agent_piece_ids or []) > 1:
        return "This period has several drafts; redraft is only for a period with one draft."
    if piece is None or run.agent_state not in ("drafted", "package_queued", "packaged", "package_failed"):
        return "There is no agent draft for this period yet. Use Draft it now."
    if piece.status not in REDRAFTABLE:
        return LOCKED.format(where=WHERE.get(piece.status, piece.status))
    if run.agent_state != "drafted":
        return LOCKED.format(where="approved")
    bound, refusal = await stage_gate.route(session, seq, run, "redraft")  # a new-flow run never uses the old pipeline slot
    if bound is not None and (refusal or bound.stub):
        return refusal or stage_gate.STUB_NO_STAGE
    if bound is None and (why := await agent.unavailable(session, "pipeline")) is not None:
        return why
    if agent.theme_missing(steps, run):
        return "Redrafting needs the period's theme. Type one on this run first."
    gap = await brief_inputs.gap_message(session, seq, piece, " ".join(part for part in (run.theme, run.notes, piece.title) if part))
    if gap:
        return gap
    if gap := await research_inputs.gap_message(session, run, piece, seq.piece_kind):
        return gap
    slot = await agent_binding.slot_of(session, bound, agent.PIPELINE_SLOT) if bound is not None else await session.get(StudioJobSlotRecord, agent.PIPELINE_SLOT)
    if slot is None:  # a named agent with no slot row: a plain refusal, never an exception
        return stage_gate.no_slot(bound) if bound is not None else "The agent's Studio slot is not set up."
    studio = agent._queue(session, run, agent="pipeline", stage="draft", now=now, extra={"piece_id": str(piece.id), "redraft": True, **(bound.extra if bound else {})}, slot=slot)  # type: ignore[arg-type]
    run.agent_state, run.agent_run_id = "queued", studio.id
    run.agent_message = "Redrafting with the Marketing content pipeline in Studio (a second paid run). The new draft replaces this one in the same piece; this one stays in History. Nothing is posted or sent."
    session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body="A redraft was started (a second paid Studio run). This draft stays in History when the new one lands.", created_at=now))
    return None


async def failed(session: AsyncSession, run: Run, why: str, now: datetime) -> None:
    """A redraft that failed leaves the first draft where it was: no Draft task for a person, the run is back to Drafted."""
    run.agent_state = "drafted"
    run.agent_message = f"The redraft didn't work ({why.rstrip('.')}). The first draft is still here in Review and send."
    if run.piece_id:
        session.add(PieceEvent(piece_id=run.piece_id, kind="comment", by_id=None, body=run.agent_message, created_at=now))


async def land(session: AsyncSession, studio: StudioRunRecord, run: Run, draft: dict[str, Any], checked: dict[str, Any] | None, notes: str | None, now: datetime) -> None:
    """Take the second draft in: it replaces the body of the same piece while that is still a draft or sent back; otherwise it is kept in History only."""
    piece = await session.get(Piece, run.piece_id) if run.piece_id else None
    if piece is None:
        return await failed(session, run, "its piece is gone", now)
    if piece.status not in REDRAFTABLE:
        session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body=f"A redraft arrived after this piece went on, so it was not applied. It is kept here:\n\n{draft['body']}", created_at=now))
        run.agent_state = "drafted"
        run.agent_message = "The redraft arrived after the piece went to review, so it was not applied. It is kept in the piece's History."
        return
    if (piece.body or "").strip():
        session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body=f"{PREVIOUS}\n\n{piece.body}", created_at=now))
    piece.title = (draft["title"] or piece.title)[:300]
    piece.body, piece.updated_at = draft["body"], now
    line = checker.short_line({"check": draft["check"]}) if draft["check"] else ""
    session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=None, body=f"Redrafted by the Marketing content pipeline in Studio (run {str(studio.id)[:8]}). " + (f"{line} See the Checker panel. " if line else "") + "The previous draft is in History.", created_at=now))
    checker.apply(piece, checked, now, replaced=True)  # a verdict about the old text must not stay on the new one
    if notes:
        run.notes = f"{run.notes}\n\n" if run.notes else ""
        run.notes += f"Research notes (agent, redraft): {notes}"
    run.agent_state = "drafted"
    run.agent_message = "Redrafted: the new draft replaced the old one in the same piece, and the old one is in its History. Nothing is posted or sent."
