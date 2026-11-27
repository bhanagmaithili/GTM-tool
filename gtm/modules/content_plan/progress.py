"""Plan's view of work in progress: for each started slot, who started its piece, who owns it and what happens next; and the open pieces that have NO slot (made in Pieces, Studio or a channel's own page), so Plan shows everything in
progress. Display only: it reads pieces and their history, writes nothing and starts nothing."""
from __future__ import annotations

import uuid
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import next_step
from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.piece_extras import user_names
from gtm.modules.content_plan import flag
from gtm.modules.content_plan.schemas import ProgressItem, SlotItem
from gtm.modules.content_sequences.models import ContentRunRecord as Run

OPEN = ("draft", "sent_back", "in_review", "approved")
STAGE = {"draft": "Draft", "sent_back": "Sent back", "in_review": "In review", "approved": "Approved"}
STARTED = "Started by "
LIMIT = 100


async def _started_by(session: AsyncSession, pieces: list[Piece], names: dict[uuid.UUID, str]) -> dict[uuid.UUID, str | None]:
    """The person who made the piece, else the line its history opens with ("Started by the sequence Blog articles")."""
    said = {pid: body for pid, body in (await session.execute(select(PieceEvent.piece_id, PieceEvent.body).where(PieceEvent.piece_id.in_([p.id for p in pieces]), PieceEvent.kind == "created"))).all()} if pieces else {}
    out: dict[uuid.UUID, str | None] = {}
    for p in pieces:
        line = (said.get(p.id) or "").strip()
        out[p.id] = names.get(p.created_by_id) if p.created_by_id and p.created_by_id in names else (line[len(STARTED):].strip() or None if line.startswith(STARTED) else None)
    return out


def _next(piece: Piece, viewer_id: uuid.UUID, names: dict[uuid.UUID, str]) -> str | None:
    line = next_step.text(piece, viewer_id, names, None, None)
    return line.removeprefix("next step: ") if line else None


async def _facts(session: AsyncSession, pieces: list[Piece], viewer_id: uuid.UUID) -> tuple[dict[uuid.UUID, str], dict[uuid.UUID, str | None]]:
    ids = {i for p in pieces for i in (p.created_by_id, p.owner_id, p.author_id, p.approver_id, p.approved_by_id) if i}
    names = await user_names(session, ids)
    return names, await _started_by(session, pieces, names)


async def annotate(session: AsyncSession, items: Iterable[SlotItem], viewer_id: uuid.UUID) -> None:
    """A slot that has its piece also says who started it, who owns it now and the next step, from the piece itself."""
    wanted = [i for i in items if i.piece_id]
    if not wanted:
        return
    found = {p.id: p for p in (await session.scalars(select(Piece).where(Piece.id.in_([i.piece_id for i in wanted])))).all()}
    names, started = await _facts(session, list(found.values()), viewer_id)
    for item in wanted:
        piece = found.get(item.piece_id)
        if piece is None:
            continue
        item.started_by, item.piece_owner = started.get(piece.id), names.get(piece.owner_id) if piece.owner_id else None
        item.next_action = _next(piece, viewer_id, names)


async def elsewhere(session: AsyncSession, viewer_id: uuid.UUID) -> list[ProgressItem]:
    """Open pieces no Plan slot made: newest change first. A piece a slot made (its piece, or one of the several a run made) is shown on its slot, never twice."""
    owned: set[str] = set()
    for piece_id, extra in (await session.execute(select(Run.piece_id, Run.agent_piece_ids).where(Run.slot_state.is_not(None) | Run.piece_id.is_not(None)))).all():
        if piece_id:
            owned.add(str(piece_id))
        owned.update(str(i) for i in (extra or []))
    rows = (await session.scalars(select(Piece).where(Piece.status.in_(OPEN)).order_by(Piece.updated_at.desc()))).all()
    pieces = [p for p in rows if str(p.id) not in owned][:LIMIT]
    names, started = await _facts(session, pieces, viewer_id)
    shown = await flag.shown_names(session)
    return [ProgressItem(piece_id=p.id, title=p.title or "Untitled", channel=(shown.get(flag.norm(p.channel)) or flag.display(p.channel) or p.channel) if p.channel else None, kind=p.kind, status=p.status, stage=STAGE.get(p.status, p.status),
                         started_by=started.get(p.id), owner=names.get(p.owner_id) if p.owner_id else None, next_action=_next(p, viewer_id, names), updated_at=p.updated_at) for p in pieces]  # fmt: skip
