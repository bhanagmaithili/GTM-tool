"""A4-3: make a Website fix from an audit finding (Marketing only). Nothing is sent, posted or published."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.content import service, site_fix
from gtm.modules.content.schemas import ContentPieceDetail
from gtm.modules.content.site_fix_schemas import FromFinding
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, NotFound

router = APIRouter(prefix="/content-pieces", tags=["content"])


@router.post("/from-finding", response_model=ContentPieceDetail, status_code=201)
async def make_site_fix_from_finding(body: FromFinding, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """The draft Website fix for an audit finding. Asking again for the same open finding returns the same piece; a finding that is fixed or dismissed makes nothing."""
    service.require_marketing(actor)
    found = await site_fix.finding_row(session, body.finding_id)
    if found is None:
        raise NotFound("That finding doesn't exist.")
    existing = await site_fix.any_piece(session, body.finding_id)  # a posted one counts: no second Website fix for the same finding
    if existing is None and found.status != "open":
        raise Conflict("That finding is already closed, so there is nothing to fix.")
    piece = existing or await site_fix.create_from_finding(session, body.finding_id, actor.user_id)
    await session.commit()
    return await service.detail(session, actor, piece)
