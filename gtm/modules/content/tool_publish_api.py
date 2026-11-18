"""Publish to a tool (X-2): the slots an admin switches on, a piece's state in its tool, its buttons (Post, Send test, Try again) and Refresh status. Marketing only. Every slot is OFF until an admin turns it on."""
from __future__ import annotations

import uuid

from fastapi import APIRouter
from sqlalchemy import select

from gtm.modules.content import draft_text, linkedin_profiles, newsletters_api, service, tool_publish_flow as flow
from gtm.modules.content import tool_publish as rules
from gtm.modules.content.schemas import ContentPieceDetail
from gtm.modules.content.tool_publish_models import PublishSlotRecord as Slot
from gtm.modules.content.tool_publish_registry import ADAPTERS, channel_gap, for_piece
from gtm.modules.content.tool_publish_schemas import PublishSlotChange, PublishSlotView, ToolPublishAction, ToolPublishDetailsIn, ToolPublishRefreshed, ToolPublishView
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["content"])  # included by gtm.modules.content.api before its /{piece_id} routes
router.include_router(linkedin_profiles.router)  # LinkedIn by hand: /linkedin-profiles
router.include_router(newsletters_api.router)  # row 18: /publish-slots/newsletters (before /publish-slots/{key})
RETRY = ToolPublishAction(name="retry", label="Try again")


def _create(adapter) -> ToolPublishAction:  # noqa: ANN001
    """An approved piece the tool has not started (it was approved before the slot was switched on): start it now, once, the same way approval does."""
    ready = adapter.first_state == "ready"
    return ToolPublishAction(name="create", label="Make it ready to post" if ready else "Create the draft now",
                             confirm=f"This starts the piece in {adapter.label} now, as if it had just been approved. Nothing is posted or sent.")


async def _slot_view(session: DbSession, slot: Slot) -> PublishSlotView:
    adapter = ADAPTERS[slot.key]
    why = await adapter.why_not(session, dict(slot.settings or {})) if adapter.why_not else None
    return PublishSlotView(key=slot.key, tool=adapter.label, kinds=list(adapter.kinds), enabled=slot.enabled, connected=why is None, why_not=why, settings=dict(slot.settings or {}), setting_names=list(adapter.setting_names))


async def _ensure_rows(session: DbSession) -> None:
    """A tool that is built has its slot row, OFF. A row a migration did not make (a slot added on a later train, or lost) is made here, so an admin can always see it and switch it on."""
    have = set((await session.scalars(select(Slot.key))).all())
    if missing := sorted(set(ADAPTERS) - have):
        for key in missing:
            session.add(Slot(key=key, enabled=False, settings={}))
        await session.commit()


@router.get("/publish-slots", response_model=list[PublishSlotView])
async def list_content_publish_slots(session: DbSession, actor: CurrentActor) -> list[PublishSlotView]:
    """The publish slots, one per tool kind, and whether each is on and connected. All are off to begin with."""
    service.require_marketing(actor)
    await _ensure_rows(session)
    rows = (await session.scalars(select(Slot).order_by(Slot.key))).all()
    return [await _slot_view(session, s) for s in rows if s.key in ADAPTERS]


@router.put("/publish-slots/{key}", response_model=PublishSlotView)
async def change_content_publish_slot(key: str, body: PublishSlotChange, session: DbSession, actor: CurrentActor) -> PublishSlotView:
    """Admins only: switch a slot on or off and keep its non-secret settings. Keys are never saved here; they belong to the tool's connection in Settings, Integrations."""
    service.require_marketing(actor)
    service.need(actor.is_admin, "Only an admin changes a publish slot.")
    await _ensure_rows(session)
    slot = await session.get(Slot, key)
    if slot is None or key not in ADAPTERS:
        raise NotFound("That publish slot doesn't exist.")
    adapter = ADAPTERS[key]
    if body.settings is not None:
        if unknown := sorted(set(body.settings) - set(adapter.setting_names)):
            raise Unprocessable(f"Not a setting of this slot: {', '.join(unknown)}.")
        if words := draft_text.check_link_names(body.settings.get("cta_links") if isinstance(body.settings.get("cta_links"), str) else None):
            raise Unprocessable(words)  # the CTA link names are one JSON object of https addresses; said in plain words, never half-saved
        kept = dict(slot.settings or {})
        for name, value in body.settings.items():
            if value in (None, "", []):
                kept.pop(name, None)
            else:
                kept[name] = value.strip() if isinstance(value, str) else [str(v).strip() for v in value if str(v).strip()]
        slot.settings = kept
    if body.enabled is not None:
        slot.enabled = body.enabled
    slot.updated_by_id, slot.updated_at = actor.user_id, utc_now_naive()
    await session.commit()
    return await _slot_view(session, slot)


async def view(session: DbSession, actor: Actor, piece) -> ToolPublishView:
    adapter = for_piece(piece)
    row = await flow.row_of(session, piece.id)
    on = await flow.adapter_on(session, piece) is not None
    state = row.state if row else "none"
    actions: list[ToolPublishAction] = []
    slot = await session.get(Slot, adapter.slot) if adapter else None
    if adapter and row and on:
        settings = dict(slot.settings or {}) if slot is not None else {}
        actions = [ToolPublishAction(name=a.name, label=a.label, confirm=a.confirm) for a in adapter.actions if rules.may_act(actor, piece, row, a, settings)]
        if row.state == "failed" and piece.status == "approved" and (actor.is_admin or actor.user_id == piece.author_id):
            actions.append(RETRY)
    open_url = (str((slot.settings or {}).get("channel_url") or "").strip() or "https://studio.youtube.com/") if slot is not None and "channel_url" in adapter.setting_names else None  # YouTube: the channel (or Studio) a person uploads on
    if adapter and on and piece.status == "approved" and (row is None or row.state == "none") and (actor.is_admin or actor.user_id == piece.author_id):
        actions.append(_create(adapter))
    return ToolPublishView(slot=adapter.slot if adapter else None, tool=adapter.label if adapter else None, on=on, state=state, words=adapter.words.get(state) if adapter else None,
                           url=row.url if row else None, note=(row.note if row else None) or (None if adapter else channel_gap(piece)), details=dict(row.details or {}) if row else {}, live_at=row.live_at if row else None,
                           checked_at=row.checked_at if row else None, detail_names=list(adapter.detail_names) if adapter else [],
                           can_edit_details=bool(adapter and adapter.detail_names and (actor.is_admin or actor.user_id == piece.author_id) and state in adapter.edit_when and piece.status != "posted"), actions=actions, can_refresh=bool(row and on and rules.may_refresh(actor, row)),
                           by_tool_only=bool(on and ((row and row.state in rules.OPEN_STATES) or (adapter and adapter.no_hand_posting and piece.status == "approved"))), open_url=open_url)  # fmt: skip


@router.post("/tool-publish-refresh", response_model=ToolPublishRefreshed)
async def refresh_content_pieces_tool_status(session: DbSession, actor: CurrentActor) -> ToolPublishRefreshed:
    """Refresh status on the list: ask every tool about its staged pieces at once. It only reads."""
    service.require_marketing(actor)
    counts = await flow.check_all(session, strict=True)
    await session.commit()
    return ToolPublishRefreshed(**counts)


@router.get("/{piece_id}/tool-publish", response_model=ToolPublishView)
async def get_content_piece_tool_publish(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ToolPublishView:
    """Where this piece stands in its tool (LinkedIn, Brevo, Gmail), and the buttons you may press."""
    service.require_marketing(actor)
    return await view(session, actor, await service.get(session, piece_id))


@router.patch("/{piece_id}/tool-publish", response_model=ToolPublishView)
async def change_content_piece_tool_details(piece_id: uuid.UUID, body: ToolPublishDetailsIn, session: DbSession, actor: CurrentActor) -> ToolPublishView:
    """Fill in what the tool needs from the author (who a mail is to, a subject line), before the piece goes out."""
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    await flow.set_details(session, actor, piece, body.details)
    await session.commit()
    return await view(session, actor, piece)


@router.post("/{piece_id}/tool-publish-refresh", response_model=ToolPublishView)
async def refresh_content_piece_tool_status(piece_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ToolPublishView:
    """Refresh status: ask the tool now whether this piece was sent or is still up. It only reads."""
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    row = await flow.row_of(session, piece.id)
    if row is None or not rules.may_refresh(actor, row):
        raise Conflict("There is nothing in a tool to check for this piece.")
    await flow.check_one(session, piece, row)
    await session.commit()
    return await view(session, actor, piece)


@router.post("/{piece_id}/tool-publish/{action}", response_model=ContentPieceDetail)
async def act_on_content_piece_tool_publish(piece_id: uuid.UUID, action: str, session: DbSession, actor: CurrentActor) -> ContentPieceDetail:
    """A button on an approved piece: Post (the owner's click is the go-live), Send test (internal addresses only), or Try again after a failure."""
    service.require_marketing(actor)
    piece = await service.get(session, piece_id)
    service.need_status(piece, "approved")
    await flow.act(session, actor, piece, action)
    await session.commit()
    return await service.detail(session, actor, piece)
