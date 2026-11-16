"""Share kit: a read-only staff page with copy buttons (everyone), marketing adds approved pieces and posts the kit to a named Chat space, each person gets their own tracked link, and 'I shared it' is counted by team."""
from __future__ import annotations

import uuid

from fastapi import APIRouter
from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.share_kit import service
from gtm.modules.share_kit.models import ShareKitItemRecord as Item
from gtm.modules.share_kit.schemas import ChatPostBody, ChatPostResult, ClickBody, ShareKitChange, ShareKitCreate, ShareKitItem, ShareKitPage, ShareKitSettings, ShareKitSummary
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/share-kit", tags=["share-kit"])


@router.get("", response_model=ShareKitPage)
async def get_share_kit(session: DbSession, actor: CurrentActor) -> ShareKitPage:
    """The staff page: live items with the viewer's own tracked link. Open to everyone signed in; read-only unless you are on the Marketing team."""
    query = select(Item).order_by(Item.created_at.desc()).limit(200)
    if not service.may_edit(actor):
        query = query.where(Item.status == "live")
    rows = list((await session.scalars(query)).all())
    return ShareKitPage(items=await service.view(session, actor, rows), can_edit=service.may_edit(actor), chat_space_name=await service.configured_space(session) if service.may_edit(actor) else None)


@router.get("/summary", response_model=ShareKitSummary)
async def get_share_kit_summary(session: DbSession, actor: CurrentActor) -> ShareKitSummary:
    """Copies and 'I shared it' people per item and per team. Marketing only."""
    service.need_editor(actor)
    return await service.summary(session)


@router.get("/settings", response_model=ShareKitSettings)
async def get_share_kit_settings(session: DbSession, actor: CurrentActor) -> ShareKitSettings:
    service.need_editor(actor)
    return ShareKitSettings(chat_space_name=await service.configured_space(session))


@router.put("/settings", response_model=ShareKitSettings)
async def put_share_kit_settings(body: ShareKitSettings, session: DbSession, actor: CurrentActor) -> ShareKitSettings:
    """Admins name the Chat space (by the name it has in Settings > Notifications) the kit is posted to. Empty clears it. Nothing is posted by saving."""
    service.need_editor(actor)
    if not actor.is_admin:
        raise Forbidden("Only an admin names the Chat space.")
    name = service.tidy(body.chat_space_name)
    if name and await service.find_space(session, name) is None:
        raise Unprocessable(f"There is no Chat space called {name} in Settings > Notifications.")
    row = await load_settings(session)
    stored = dict(row.event_sweeps or {})
    if name:
        stored[service.SPACE_KEY] = name
    else:
        stored.pop(service.SPACE_KEY, None)
    row.event_sweeps = stored
    await session.commit()
    return ShareKitSettings(chat_space_name=name)


@router.post("", response_model=ShareKitItem, status_code=201)
async def create_share_kit_item(body: ShareKitCreate, session: DbSession, actor: CurrentActor) -> ShareKitItem:
    """Put an approved piece into the share kit. Its text and link fill the item unless you give your own. Nothing is posted."""
    service.need_editor(actor)
    piece = await session.get(Piece, body.piece_id)
    if piece is None:
        raise NotFound("That piece doesn't exist.")
    if piece.status not in ("approved", "posted"):
        raise Conflict("Only an approved piece goes into the share kit.")
    now = utc_now_naive()
    item = Item(id=uuid.uuid4(), piece_id=piece.id, title=service.tidy(body.title) or piece.title, text=(body.text if body.text is not None else piece.body) or "", link=service.web_link(body.link or piece.posted_url or piece.link),
                campaign=service.tidy(body.campaign), status="live", created_by_id=actor.user_id, created_at=now, updated_at=now)  # fmt: skip
    session.add(item)
    await session.commit()
    return (await service.view(session, actor, [item]))[0]


@router.patch("/{item_id}", response_model=ShareKitItem)
async def change_share_kit_item(item_id: uuid.UUID, body: ShareKitChange, session: DbSession, actor: CurrentActor) -> ShareKitItem:
    """Edit the text, link or campaign, or archive it (staff stop seeing it)."""
    service.need_editor(actor)
    item = await service.get(session, item_id)
    sent = body.model_dump(exclude_unset=True)
    if "title" in sent and not service.tidy(sent["title"]):
        raise Unprocessable("The title can't be empty.")
    if "link" in sent:
        sent["link"] = service.web_link(sent["link"])
    if item.piece_id is not None and sent.get("text") is not None and sent["text"] != item.text:
        raise Unprocessable("This text was approved with its piece. Edit the piece and add it to the kit again.")  # words that go out under staff names must not change after approval
    for key, value in sent.items():
        setattr(item, key, service.tidy(value) if key in ("title", "campaign") else value)
    item.updated_at = utc_now_naive()
    await session.commit()
    return (await service.view(session, actor, [item]))[0]


@router.post("/{item_id}/clicks", response_model=ShareKitItem)
async def click_share_kit_item(item_id: uuid.UUID, body: ClickBody, session: DbSession, actor: CurrentActor) -> ShareKitItem:
    """Count a Copy press or the person's 'I shared it' (once per person per item), under their team."""
    item = await service.get(session, item_id)
    await service.record_click(session, actor, item, body.kind)
    await session.commit()
    return (await service.view(session, actor, [item]))[0]


@router.post("/{item_id}/post-to-chat", response_model=ChatPostResult)
async def post_share_kit_to_chat(item_id: uuid.UUID, body: ChatPostBody, session: DbSession, actor: CurrentActor) -> ChatPostResult:
    """Post this approved kit to the named Chat space (set by an admin). A person presses this; nothing posts by itself, and outside production only allowlisted spaces hear anything."""
    service.need_editor(actor)
    item = await service.get(session, item_id)
    space = await service.post_to_chat(session, actor, item, body.again)
    await session.commit()
    return ChatPostResult(posted=True, space=space, item=(await service.view(session, actor, [item]))[0])
