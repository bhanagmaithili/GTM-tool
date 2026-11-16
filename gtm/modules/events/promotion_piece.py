"""E46-3: a promotion item on an event's Logistics opens a linked Review and send piece, and shows where that piece stands.

The piece is an ordinary content piece (a draft owned by whoever opened it, waiting on them until they send it for review), so the Marketing team's
approval order, claim checks and Mark as posted apply unchanged. Nothing is published or sent here. Opening it twice returns the same piece.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import posting
from gtm.modules.content import service as content
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.events import logistics_service as service
from gtm.modules.events.logistics_models import EventPromotionRecord
from gtm.modules.events.logistics_schemas import PromotionPiece
from gtm.platform.auth import Actor

# What each promotion type is in Review and send. A website tag and an email signature are set up, not written and approved, so they get a general piece.
PIECE_KIND = {
    "post": "post",
    "ad": "ad_copy",
    "email": "email_template",
    "landing": "page",
    "tag": "other",
    "signature": "other",
}


async def pieces_of(session: AsyncSession, promos: list[EventPromotionRecord]) -> dict[uuid.UUID, PromotionPiece]:
    ids = {p.piece_id for p in promos if p.piece_id}
    if not ids:
        return {}
    rows = (
        await session.execute(
            select(
                ContentPieceRecord.id,
                ContentPieceRecord.status,
                ContentPieceRecord.posted_url,
                ContentPieceRecord.posted_at,
            ).where(ContentPieceRecord.id.in_(ids))
        )
    ).all()
    return {
        r.id: PromotionPiece(id=r.id, status=r.status, posted_url=r.posted_url, posted_at=r.posted_at) for r in rows
    }


async def open_piece(
    session: AsyncSession, event_id: uuid.UUID, promotion_id: uuid.UUID, actor: Actor, now: datetime
) -> EventPromotionRecord:
    """Make the piece (a draft) for this promotion item and link them. Marketing people only, like Review and send itself. The caller commits."""
    content.require_marketing(actor)
    row = await service.row_of(session, EventPromotionRecord, event_id, promotion_id)
    if row.piece_id and await session.get(ContentPieceRecord, row.piece_id) is not None:
        return row
    event = await service.event_of(session, event_id)
    title = f"{event.name}: {row.title or row.type}"[:300]
    kind = PIECE_KIND.get(row.type, "other")
    piece = ContentPieceRecord(
        id=uuid.uuid4(), kind=kind, title=content.need_title(title), body="", link=content.tidy(row.link), channel=None, program=None, status="draft",
        author_id=actor.user_id, owner_id=row.owner_id or actor.user_id, approver_id=await posting.standing_approver(session, kind), fact_ids=[], created_by_id=actor.user_id, created_at=now, updated_at=now,
    )  # fmt: skip
    session.add(piece)
    await session.flush()
    content.log(session, piece, actor, "created", f"Opened from the promotion list of {event.name}.")
    row.piece_id, row.updated_at = piece.id, now
    if row.status == "planned":
        row.status = "in_progress"
    await session.flush()
    return row
