"""Publish (M-2.11, Phase 1 track F): approved pieces by destination. Framer is draft-only (the live-page check marks it posted), LinkedIn is by hand, Brevo is draft-only.
Nothing here posts, sends or schedules. Marketing only; open to Raghav (marketing_admin) and the people an admin names, for channels an admin switched to the new flow. Off by default."""
from __future__ import annotations

import uuid


from fastapi import APIRouter

from gtm.modules.content import posting, service as content
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.schemas import ContentPieceDetail, MarkPosted, Status
from gtm.modules.content import tool_publish as tool_rules
from gtm.modules.content_publish import access, brevo_draft, framer_draft, service, test_title
from gtm.modules.content_publish.schemas import BrevoDraft, Destination, FramerDraftIn, FramerView, LinkedinPosted, MarkPostedIn, NewFlowSettings, PieceDoor, PieceList, PublishProfileIn, PublishList

from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/content-publish", tags=["content-publish"])


@router.get("", response_model=PublishList)
async def list_publish_rows(session: DbSession, actor: CurrentActor, destination: Destination | None = None) -> PublishList:
    """Approved and posted pieces of the channels on the new flow, by destination. Anyone who sees the Marketing menu may open it (read only); every write on a row keeps its own gate."""
    on = await access.need_read_access(session, actor)
    return PublishList(rows=await service.rows(session, on, destination, actor))


@router.get("/pieces", response_model=PieceList)
async def list_pieces(session: DbSession, actor: CurrentActor, status: Status | None = None, channel: str | None = None) -> PieceList:
    """Content > Pieces: every piece of the channels on the new flow, by where it is. Read only; each row opens the piece page. Same door as the page: Raghav's role or named people."""
    on = await access.need_pieces_access(session, actor)
    rows, channels = await service.piece_rows(session, on, status, channel)
    return PieceList(rows=rows, channels=channels)


@router.get("/settings", response_model=NewFlowSettings)
async def get_publish_settings(session: DbSession, actor: CurrentActor) -> NewFlowSettings:
    await access.need_access(session, actor)
    return NewFlowSettings(**await service.settings_view(session))


@router.put("/settings", response_model=NewFlowSettings)
async def put_publish_settings(body: NewFlowSettings, session: DbSession, actor: CurrentActor) -> NewFlowSettings:
    """Admins only: who may open the new Publish page besides Raghav. Which channels it shows is each channel's own new-flow switch (Workflows)."""
    content.require_marketing(actor)
    content.need(actor.is_admin, "Only an admin turns the new Publish flow on.")
    await service.save_settings(session, body.people)
    await session.commit()
    return NewFlowSettings(**await service.settings_view(session))


@router.get("/{piece_id}/page", response_model=PieceDoor)
async def piece_page_door(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> PieceDoor:
    """The piece page's door: open only when the piece's channel has the new flow on and you are Raghav's role or named. Reads only; the page's buttons use the existing approval endpoints."""
    content.require_marketing(actor)
    piece = await content.get(session, piece_id)
    if not await access.may_open_pieces(session, actor):
        return PieceDoor(open=False)
    keys, _ = await service.flow_channels(session)
    if not (access.channel_on(await access.on_channels(session), piece.channel) or piece.id in await service.run_pieces(session, keys)):
        return PieceDoor(open=False)
    return PieceDoor(open=True, is_test=test_title.looks_like_test(piece.title), steps=await service.flow_steps(session, piece.id), needs_attention=await service.attention_of(session, piece.id), agent_note=await service.agent_note_of(session, piece.id), package=(await service.packages(session, [piece.id])).get(piece.id))


async def _linkedin_piece(session: DbSession, actor, piece_id: uuid.UUID):
    on = await access.need_access(session, actor)
    piece = await content.get(session, piece_id)
    if not access.channel_on(on, piece.channel) or service.destination_of(piece) != "linkedin":
        raise NotFound("That is not a LinkedIn piece on the new Publish flow.")
    content.need(content.may_edit(actor, piece) or actor.can("marketing_admin"), "Only its author, whoever makes it live, or an admin can do this.")
    return piece


@router.put("/{piece_id}/profile", response_model=ContentPieceDetail)
async def choose_profile(piece_id: uuid.UUID, body: PublishProfileIn, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """LinkedIn: the author chooses which profile the post goes on. Kept in the piece's story; nothing is opened or posted."""
    piece = await _linkedin_piece(session, actor, piece_id)
    content.need_status(piece, "approved")
    if body.profile not in {c.key for c in await service.profile_choices(session)}:
        raise Unprocessable("Choose one of the saved profiles.")
    session.add(Event(piece_id=piece.id, kind="publish_details", by_id=actor.user_id, body=f"{service.PROFILE_TAG}{body.profile}"))
    await session.commit()
    return await content.detail(session, actor, piece)


@router.post("/{piece_id}/linkedin-posted", response_model=ContentPieceDetail)
async def mark_linkedin_posted(piece_id: uuid.UUID, body: LinkedinPosted, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """LinkedIn: after posting by hand, say where. The post address is required. Delegates to Mark as posted, so the asset and the measure are the same as today."""
    piece = await _linkedin_piece(session, actor, piece_id)
    address = service.linkedin_address(body.url)
    return await posting.mark_content_piece_posted(piece.id, MarkPosted(url=address, how="link"), session, actor)


@router.post("/{piece_id}/framer-draft", response_model=FramerView)
async def put_in_framer_as_draft(piece_id: uuid.UUID, body: FramerDraftIn, session: DbSession, actor: CurrentActor) -> FramerView:
    """Framer: write the agent's packaged page as a DRAFT item in the website's Framer CMS (found by the piece's CRM id, so a second press updates the same item). Nothing goes live: the client has no publish call and a person makes it live in Framer; the hourly check marks it posted. Needs the author or an admin, an approved piece with a package, and `confirmed`."""
    on = await access.need_access(session, actor)
    piece = await content.get(session, piece_id)
    keys, _ = await service.flow_channels(session)
    if not (access.channel_on(on, piece.channel) or piece.id in await service.run_pieces(session, keys)):
        raise NotFound("That piece is not on the new flow.")
    try:
        row = await framer_draft.put_draft(session, actor, piece, confirmed=body.confirmed)
    except tool_rules.ToolSaysNo as why:
        raise Unprocessable(str(why)) from None
    await session.commit()
    return FramerView(**framer_draft.view_of(row, await framer_draft.package_of(session, piece.id), piece, True))


@router.post("/{piece_id}/mark-posted", response_model=ContentPieceDetail)
async def mark_posted_by_hand(piece_id: uuid.UUID, body: MarkPostedIn, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """Hand-posting, any destination: after posting it where it goes, say where. The address is required (a test address is allowed); a LinkedIn piece needs a LinkedIn address. Nothing is posted or sent from here; it delegates to Mark as posted.
    Who may: decided PER PIECE (an admin, its author, the channel's owner, the person on its Publish step), not by the Publish page's named-people list: a person on another channel is refused with words."""
    on = await access.need_read_access(session, actor)
    piece = await content.get(session, piece_id)
    keys, _ = await service.flow_channels(session)
    if not (access.channel_on(on, piece.channel) or piece.id in await service.run_pieces(session, keys)):
        raise NotFound("That piece is not on the new flow.")
    await access.need_mark_posted(session, actor, piece)
    content.need_status(piece, "approved")
    where = service.destination_of(piece)
    address = service.linkedin_address(body.url) if where == "linkedin" else service.any_address(body.url)
    if where == "youtube":  # by hand: the old YouTube tool's "no hand posting" rule does not apply to a new-flow video; same who-may and approved-only rules, same posting
        await posting.apply_posted(session, actor.user_id, piece, address, None)
        await session.commit()
        return await content.detail(session, actor, piece)
    return await posting.mark_content_piece_posted(piece.id, MarkPosted(url=address, how="link"), session, actor)


@router.post("/{piece_id}/brevo-draft", response_model=BrevoDraft)
async def make_brevo_draft(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> BrevoDraft:
    """Newsletter: make the Brevo draft from the agent's package, or update the draft already made. DRAFT ONLY: nothing is sent, scheduled or changed in status; a second press updates the same draft. Same who-may as the other Publish writes."""
    on = await access.need_access(session, actor)
    piece = await content.get(session, piece_id)
    keys, _ = await service.flow_channels(session)
    if not (access.channel_on(on, piece.channel) or piece.id in await service.run_pieces(session, keys)) or service.destination_of(piece) != "brevo":
        raise NotFound("That is not a newsletter on the new Publish flow.")
    content.need(content.may_edit(actor, piece) or actor.can("marketing_admin"), "Only its author, whoever makes it live, or an admin can do this.")
    shown = await brevo_draft.make(session, piece, actor.user_id, utc_now_naive())
    await session.commit()
    return shown
