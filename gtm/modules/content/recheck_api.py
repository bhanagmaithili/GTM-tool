"""Re-check: a person asks the Checker to read their edited draft again. One paid Studio run, never twice for the same text, never while one is running; the verdict lands on the piece and in History."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.content import service
from gtm.modules.content.schemas import ContentPieceDetail
from gtm.modules.content_sequences import recheck
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict
from gtm.platform.types import utc_now_naive

router = APIRouter()


@router.post("/{piece_id}/recheck", response_model=ContentPieceDetail)
async def recheck_content_piece(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """Queue ONE Checker run on the text as it is now (a paid Studio run: the button asks first). Its verdict shows in the Checker panel when it lands."""
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    service.need(service.may_recheck(actor, piece, (await service.step_people(session, piece))[0]), "Only its author, its owner or an admin can ask for a re-check.")
    run = await recheck.run_of(session, piece)
    now = utc_now_naive()
    await recheck.expire(session, piece, now)
    reason = await recheck.why_not(session, piece, run, now)
    if reason is not None or run is None:
        raise Conflict(reason or recheck.NOT_PIPELINE)
    await recheck.start(session, piece, run, why="after_edit", now=now)
    service.log(session, piece, actor, "comment", "Re-check asked: the Checker is reading the text as it is now.")
    await session.commit()
    return await service.detail(session, actor, piece)
