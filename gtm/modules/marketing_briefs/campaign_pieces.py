"""The Ad copy pieces a campaign carries (C27-1). Only a piece of kind ad_copy can be linked; whether it is approved is the piece's own status, set by its approval chain (Vaisakh, Avinash, Raghav is Marketing's setting). Nothing is sent."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_assets.service import require_marketing
from gtm.modules.marketing_briefs import campaign_service
from gtm.modules.marketing_briefs.ads_models import CampaignPieceRecord as Link
from gtm.modules.marketing_briefs.ads_schemas import MarketingCampaignPiece, MarketingCampaignPieceList
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

APPROVED = ("approved", "posted")


async def pieces_of(session: AsyncSession, campaign_id: uuid.UUID) -> list[Piece]:
    return list((await session.scalars(select(Piece).join(Link, Link.piece_id == Piece.id).where(Link.campaign_id == campaign_id).order_by(Link.created_at))).all())


async def listing(session: AsyncSession, actor: Actor, campaign_id: uuid.UUID) -> MarketingCampaignPieceList:
    require_marketing(actor)
    await campaign_service.get(session, campaign_id)
    rows = await pieces_of(session, campaign_id)
    names = {u.id: u.name for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_([r.owner_id for r in rows if r.owner_id])))).all()} if rows else {}
    items = [MarketingCampaignPiece(piece_id=r.id, title=r.title, status=r.status, owner=PersonRef(id=r.owner_id, name=names.get(r.owner_id, "")) if r.owner_id else None, chain_step=r.chain_step or 0) for r in rows]
    return MarketingCampaignPieceList(items=items, all_approved=bool(rows) and all(r.status in APPROVED for r in rows))


async def link(session: AsyncSession, actor: Actor, campaign_id: uuid.UUID, piece_id: uuid.UUID) -> MarketingCampaignPieceList:
    require_marketing(actor)
    await campaign_service.get(session, campaign_id)
    piece = await session.get(Piece, piece_id)
    if piece is None:
        raise NotFound("No such piece.")
    if piece.kind != "ad_copy":
        raise Unprocessable("Only a piece of kind Ad copy can be linked to a campaign.")
    if await session.scalar(select(Link.id).where(Link.campaign_id == campaign_id, Link.piece_id == piece_id)):
        raise Conflict("That piece is already linked to this campaign.")
    session.add(Link(id=uuid.uuid4(), campaign_id=campaign_id, piece_id=piece_id, linked_by_id=actor.user_id))
    await session.commit()
    return await listing(session, actor, campaign_id)


async def unlink(session: AsyncSession, actor: Actor, campaign_id: uuid.UUID, piece_id: uuid.UUID) -> MarketingCampaignPieceList:
    require_marketing(actor)
    row = await session.scalar(select(Link).where(Link.campaign_id == campaign_id, Link.piece_id == piece_id))
    if row is None:
        raise NotFound("That piece is not linked to this campaign.")
    await session.delete(row)
    await session.commit()
    return await listing(session, actor, campaign_id)
