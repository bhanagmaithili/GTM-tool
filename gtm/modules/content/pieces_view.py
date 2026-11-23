"""The Pieces page's tabs (P1): To review (waits on me), Pending approval (in review, with someone else), Ready to publish (approved), Published (posted), All. NEW-flow channel pieces only: pieces of an old-flow channel (or no channel) are never listed here, and nothing is deleted or changed.

The rows and the counts come from the same functions, so a tab's number equals its rows. Test titles stay out, as in every queue.
"""
from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import comments, piece_fields, piece_link, queues
from gtm.modules.content.models import ContentPieceRecord as Piece

View = Literal["review", "pending", "ready", "published", "all"]
LIMIT = 500


async def new_flow_only(session: AsyncSession, pieces: list[Piece]) -> list[Piece]:
    """Keep the pieces whose channel is on the new flow (the same test the piece's ``new_flow`` field uses), and every Website fix."""
    on = await piece_fields.records(session)
    return [p for p in pieces if p.kind == "site_fix" or piece_fields.record_of(on, p.channel) is not None]  # a Website fix (audit channel, whatever the finding's channel name) is always on the new flow


async def _by_status(session: AsyncSession, status: str) -> list[Piece]:
    return list((await session.scalars(select(Piece).where(Piece.status == status, queues.not_test()).order_by(Piece.updated_at.desc(), Piece.id))).all())


async def _review_or_pending(session: AsyncSession, user_id: uuid.UUID, view: str) -> list[Piece]:
    """To review: my drafts and sent-back pieces, the pieces in review whose current step is mine, and my own pieces in review that wait for my answer to a comment. Pending: every other piece in review. A piece in review with an open reviewer comment is the AUTHOR's (comments.with_author), not the reviewer's."""
    in_review = await _by_status(session, "in_review")
    back = await comments.with_author(session, in_review)
    step = [p for p in await queues.rows(session, user_id, "to_approve") if p.id not in back]
    mine = {p.id: p for p in [*await queues.rows(session, user_id, "my_drafts"), *step, *[p for p in in_review if p.id in back and p.author_id == user_id]]}
    if view == "review":
        return sorted(mine.values(), key=lambda p: (p.updated_at, str(p.id)), reverse=True)
    return [p for p in in_review if p.id not in mine]


async def rows(session: AsyncSession, user_id: uuid.UUID, view: View, status: str | None = None) -> list[Piece]:
    if view in ("review", "pending"):
        found_rows = await _review_or_pending(session, user_id, view)
    elif view in ("ready", "published"):  # approved and not yet posted; posted
        found_rows = await _by_status(session, "approved" if view == "ready" else "posted")
    else:
        found_rows = await queues.all_pieces(session, user_id)
    found_rows = await new_flow_only(session, found_rows)
    return [p for p in found_rows if not status or p.status == status][:LIMIT]


async def counts(session: AsyncSession, user_id: uuid.UUID) -> dict[str, int]:
    """Every tab's number (new-flow pieces only), from the same rows as the tab; ``all_new_flow`` is the All tab."""
    n = {view: len(await rows(session, user_id, view)) for view in ("review", "pending", "ready", "published")}  # type: ignore[arg-type]
    return {**n, "all_new_flow": len(await rows(session, user_id, "all"))}


async def to_approve_count(session: AsyncSession, user_id: uuid.UUID) -> int:
    """My day's 'waiting for your approval' tile, new-flow pieces only (the list shows the same pieces)."""
    mine = await new_flow_only(session, await queues.rows(session, user_id, "to_approve"))
    return len([p for p in mine if p.id not in await comments.with_author(session, mine)])


async def my_day_pieces(session: AsyncSession, user_id: uuid.UUID, waiting: list[Piece]) -> tuple[list[Piece], set[uuid.UUID]]:
    """My day's piece rows with the comment rule applied: a piece in review with an open reviewer comment is a row for its AUTHOR (to answer it), not for the reviewer. Returns (rows, the ids that are the author's to answer). New-flow pieces only."""
    mine = await new_flow_only(session, [p for p in waiting if p.status != "in_review" or user_id in (p.approver_id, p.owner_id)])
    own = [p for p in await _by_status(session, "in_review") if p.author_id == user_id and p.id not in {m.id for m in mine}]
    candidates = [*mine, *await new_flow_only(session, own)]
    back = await comments.with_author(session, candidates)
    mine_ids = {p.id for p in mine}
    rows_ = [p for p in candidates if (p.id in mine_ids and (p.id not in back or p.author_id == user_id)) or (p.id not in mine_ids and p.id in back)]
    return rows_, {p.id for p in rows_ if p.id in back and p.author_id == user_id}


async def waiting_on(session: AsyncSession, piece: Piece, viewer_id: uuid.UUID) -> bool:
    """Whether the piece is waiting on THIS person: the same rule as the To review view (a draft or sent-back piece is its author's; in review it is the author's while a reviewer's comment waits, else the current reviewer's)."""
    if piece.status in ("draft", "sent_back"):
        return piece.author_id == viewer_id
    if piece.status != "in_review":
        return False
    if piece.id in await comments.with_author(session, [piece]):
        return piece.author_id == viewer_id
    return any(p.id == piece.id for p in await queues.rows(session, viewer_id, "to_approve"))


async def link_for(session: AsyncSession, piece: Piece, viewer_id: uuid.UUID) -> str:
    """The link to this piece for this viewer: /marketing/pieces?tab=...&piece=<id> (content/piece_link.py)."""
    return piece_link.piece_path(piece.id, piece.status, await waiting_on(session, piece, viewer_id))
