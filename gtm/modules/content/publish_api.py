"""The publish step, P1: the website sections an admin allows, and a piece's publish details (slug, meta texts, section), and Refresh status (inert until P2). Nothing here talks to Studio or the website."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.content import publish, publish_flow, service
from gtm.modules.content.publish_schemas import PublishDetailsIn, PublishTargets, PublishTargetsChange
from gtm.modules.content.schemas import ContentPieceDetail
from gtm.modules.marketing_assets.service import slug as make_slug
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Unprocessable

router = APIRouter(tags=["content"])  # included by gtm.modules.content.api before its /{piece_id} routes


@router.get("/publish-targets", response_model=PublishTargets)
async def get_content_publish_targets(session: DbSession, actor: CurrentActor) -> PublishTargets:
    """The website sections a page or article can go to (an admin keeps the list; empty to begin with)."""
    service.require_marketing(actor)
    return PublishTargets(targets=await publish.targets(session))


@router.put("/publish-targets", response_model=PublishTargets)
async def put_content_publish_targets(body: PublishTargetsChange, session: DbSession, actor: CurrentActor) -> PublishTargets:
    """Admins only: the whole short list of website sections."""
    service.require_marketing(actor)
    service.need(actor.is_admin, "Only an admin changes the website sections.")
    names = [" ".join(t.split()) for t in body.targets]
    if any(not 0 < len(n) <= 80 for n in names) or len({n.lower() for n in names}) != len(names):
        raise Unprocessable("Each section needs a name of 1 to 80 characters, and none twice.")
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), publish.TARGETS_KEY: names}
    await session.commit()
    return PublishTargets(targets=await publish.targets(session))


@router.patch("/{piece_id}/publish-details", response_model=ContentPieceDetail)
async def change_content_piece_publish_details(piece_id: uuid.UUID, body: PublishDetailsIn, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """Fill in how a page or article goes to the website: the end of its address, the meta texts and the section. Its author or an admin, before it is with the website."""
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    if not publish.eligible(piece):
        raise Unprocessable("Only a page, an article or a comparison page goes to the website from here.")
    service.need(actor.is_admin or actor.user_id == piece.author_id, "Only its author or an admin can change these details.")
    if not publish.may_edit_details(actor, piece):
        raise Conflict("These can't change while it is with the website or once it is posted.")
    sent = body.model_dump(exclude_unset=True)
    if sent.get("slug"):
        if not (slug := make_slug(sent["slug"])):
            raise Unprocessable("The end of the address needs letters or numbers.")
        sent["slug"] = slug
    if sent.get("target") is not None and (sent["target"] or "").strip():
        sent["target"] = " ".join(sent["target"].split())
        if sent["target"] not in await publish.targets(session):
            raise Unprocessable("Pick one of the website sections an admin has set up.")
    for name, value in sent.items():
        setattr(piece, f"publish_{name}", service.tidy(value))
    service.log(session, piece, actor, "publish_details")
    await session.commit()
    return await service.detail(session, actor, piece)


@router.post("/{piece_id}/publish-refresh", response_model=ContentPieceDetail)
async def refresh_content_piece_publish_status(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """Refresh status: ask the website whether a staged piece is live yet (a team member deploys it in Framer). It only reads. Until the Studio check is connected (P2) it says so."""
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    if not publish.may_refresh(actor, piece):
        raise Conflict("There is nothing staged on the website to check for this piece.")
    await publish_flow.check_status(session, piece)
    await session.commit()
    return await service.detail(session, actor, piece)
