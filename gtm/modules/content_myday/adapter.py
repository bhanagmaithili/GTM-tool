"""The ONE adapter that says which piece or slot is in which step on a person now.

Today it reads what exists: the shared next-action resolver (``content_sequences.piece_next``), ``queues`` (who waits on a piece, who makes it live) and the piece status. When Plan slots (track D) and the
per-run step state (track H) land, only this file changes: ``StepOn`` stays the same, so the endpoint and the screen do not. It reads only; it creates no task, no copy, no notification, and starts nothing.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import queues
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import piece_next
from gtm.modules.marketing_plan import program_match
from gtm.modules.marketing_plan.models import ChannelRecord

# The resolver's step kinds (and the piece status behind them) in the names the channel types give their steps.
STEP_NAMES = {"theme_request": ("Topic and brief",), "agent": ("Draft",), "draft": ("Draft",), "review": ("Author review",), "approve": ("Approval",), "publish": ("Publish",)}


@dataclass(frozen=True)
class StepOn:
    """A piece or slot whose current step is on the viewer."""

    kind: str  # piece | slot
    id: uuid.UUID
    title: str
    channel_id: uuid.UUID
    step: str
    due_on: date | None
    state: str
    sentence: str | None
    screen: str  # piece | plan | research
    target_id: str


def name_of(kind: str | None, on_steps: list[str], fallback: str) -> str:
    """The channel's own name for a step of this kind (its steps may be renamed or switched off); the resolver's label when the channel has none."""
    for want in STEP_NAMES.get(kind or "", ()):
        found = next((s for s in on_steps if s.strip().lower() == want.lower()), None)
        if found:
            return found
    return fallback


def _kind_of(piece: Piece) -> str:
    if piece.status == "in_review":
        return "approve"
    if piece.status == "approved":
        return "publish"
    return "draft" if not (piece.body or "").strip() else "review"


def _fallback(kind: str) -> str:
    return {"approve": "Approval", "publish": "Publish", "draft": "Draft", "review": "Author review"}.get(kind, "Draft")


async def pieces_on(session: AsyncSession, viewer_id: uuid.UUID, channels: dict[str, ChannelRecord], steps_of: dict[uuid.UUID, list[str]], today: date) -> list[StepOn]:
    """Pieces of the given channels (by loose name key) whose step is on the viewer: waiting on them to write or fix it, to approve it, or to make it live (the Review & send queues' own rules)."""
    writing = (Piece.owner_id == viewer_id) & Piece.status.in_(queues.DRAFTING_STATUSES) & queues.not_test()  # a draft, or sent back: with its owner
    mine = or_(writing, queues.where_for("to_approve", viewer_id), queues.where_for("ready_to_make_live", viewer_id))  # in review: the current approver; approved: whoever makes it live
    out: list[StepOn] = []
    for piece in (await session.scalars(select(Piece).where(mine).order_by(Piece.updated_at.desc(), Piece.id))).all():
        channel = channels.get(program_match.channel_key(piece.channel, loose=True))
        if channel is None:
            continue
        resolved = await piece_next.resolved(session, piece, today, viewer_id, "my_day")
        if resolved is not None and not (piece.body or "").strip() and piece_next.empty_step(resolved, lambda _i: "someone", viewer_id) == "the agent drafts it":
            continue  # the agent is on it: nobody's step
        if piece_next.waits_for_theme(resolved) and resolved is not None and resolved.who not in (None, viewer_id):
            continue  # someone else chooses the theme
        kind = _kind_of(piece)
        step = name_of(resolved.kind if resolved is not None and resolved.kind in STEP_NAMES else kind, steps_of.get(channel.id, []), (resolved.label if resolved is not None and resolved.label else _fallback(kind)))
        out.append(StepOn("piece", piece.id, piece.title, channel.id, step, resolved.due_on if resolved is not None else None, resolved.state if resolved is not None else "on_track",
                          piece_next.one_line(resolved) if resolved is not None and resolved.kind != "part_of" else None, "piece", str(piece.id)))
    return out


async def slots_on(session: AsyncSession, viewer_id: uuid.UUID, channels: dict[str, ChannelRecord], steps_of: dict[uuid.UUID, list[str]], today: date) -> list[StepOn]:
    """Plan slots (To plan and Research) on the viewer. Slots do not exist until track D (content_plan) lands: none yet."""
    return []
