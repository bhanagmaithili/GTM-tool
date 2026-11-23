"""WHO a piece is waiting on, in ONE place (P1): the piece page's header, the Pieces list rows and the Ready to publish / Published lists all read this, so they cannot disagree.

draft or sent back: the author. In review: the author while a person's comment waits for an answer (comments.with_author), else the current reviewer (``approver_id`` holds the current step's person). Approved: whoever makes it live (the publisher), else the author. Posted: nobody.
The list rows used to read ``owner_id`` and the header a step-based guess; the owner is stale after an approval (it goes back to the author), which is why two real pieces read differently.
"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import comments, piece_extras
from gtm.modules.content.models import ContentPieceRecord as Piece


async def of(session: AsyncSession, pieces: list[Piece], publishers: dict[uuid.UUID, uuid.UUID | None] | None = None) -> dict[uuid.UUID, uuid.UUID | None]:
    """piece id -> the user id it waits on (None: nobody, or not known)."""
    makers = publishers if publishers is not None else await piece_extras.publishers(session, pieces)
    back = await comments.with_author(session, pieces)
    out: dict[uuid.UUID, uuid.UUID | None] = {}
    for p in pieces:
        if p.status == "posted":
            out[p.id] = None
        elif p.status == "approved":
            out[p.id] = makers.get(p.id) or p.author_id
        elif p.status == "in_review" and p.id not in back:
            out[p.id] = p.approver_id
        else:
            out[p.id] = p.author_id
    return out
