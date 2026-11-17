"""Author voices and the byline check (Marketing). Nothing is sent from here."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.author_voice import byline_check, service
from gtm.modules.author_voice.schemas import AuthorVoice, AuthorVoiceChange, BylineCheck
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import NotFound
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/author-voices", tags=["author-voice"])
check_router = APIRouter(prefix="/content-pieces", tags=["author-voice"])


@router.get("/{user_id}", response_model=AuthorVoice)
async def get_author_voice(user_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> AuthorVoice:
    """One person's recorded voice (empty when none yet)."""
    service.require_marketing(actor)
    return service.view(user_id, await service.get_row(session, user_id))


@router.put("/{user_id}", response_model=AuthorVoice)
async def put_author_voice(user_id: uuid.UUID, body: AuthorVoiceChange, session: DbSession, actor: CurrentActor) -> AuthorVoice:
    """Replace a voice: the person themselves or an admin. At most 5 samples and 20 topics are kept."""
    service.require_marketing(actor)
    row = await service.save(session, actor, user_id, body, utc_now_naive())
    await session.commit()
    return service.view(user_id, row)


@check_router.get("/{piece_id}/byline-check", response_model=BylineCheck)
async def get_byline_check(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> BylineCheck:
    """The byline check for a founder or leader post; anything else says it does not apply."""
    service.require_marketing(actor)
    piece = await session.get(Piece, piece_id)
    if piece is None:
        raise NotFound("That piece doesn't exist.")
    return await byline_check.check(session, piece)
