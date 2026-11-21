"""The two paid-run buttons a piece's drawer offers for the sequence run that made it (M-1): Draft it now (an empty agent draft) and Package again (a failed package).

Read only: this says whether the buttons show; pressing one calls the run's own endpoints (``POST /runs/{id}/draft`` and ``POST /runs/{id}/package-again``) with the same guards and, in the drawer, an ask-first
dialog. Nothing here starts a run. Shown to the people those endpoints accept: the sequence's owner, its creator or an admin, on an approved sequence with an agent Draft step.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.schemas import PieceRunActions
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.platform.auth import Actor


async def block(session: AsyncSession, actor: Actor, piece: Piece, run) -> PieceRunActions | None:  # noqa: ANN001 - the run the piece_extras read found
    """None for a piece no run made, or when the viewer may press neither button."""
    if run is None:
        return None
    from gtm.modules.content_sequences import agent, service  # lazy: content.service imports this module, and content_sequences.service imports content.service

    seq = await session.get(Sequence, run.sequence_id)
    if seq is None or seq.status != "approved" or not service.may_edit(actor, seq):
        return None
    step = agent.agent_step(list((await session.scalars(select(Step).where(Step.sequence_id == seq.id).order_by(Step.position))).all()))
    if step is None:
        return None
    empty = not (piece.body or "").strip()
    draft_now = empty and piece.status in ("draft", "sent_back") and (not run.agent_state or run.agent_state in ("waiting", "failed"))
    package_again = step.agent == "pipeline" and run.agent_state == "package_failed" and run.piece_id == piece.id and piece.status == "approved"
    if not (draft_now or package_again):
        return None
    return PieceRunActions(run_id=run.id, can_draft_now=draft_now, can_package_again=package_again)
