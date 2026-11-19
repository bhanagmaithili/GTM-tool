"""The Marketing backlog: candidate items per channel, decided on by the channel's owner. Nothing is sent from here."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query
from sqlalchemy import select

from gtm.modules.marketing_backlog import approval, fill_waiting, intel, ordering, service
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.marketing_backlog.schemas import AcceptStep, AcceptStepChange, BacklogChannel, BacklogItem, BacklogItemDetail, BacklogItemChange, BacklogItemCreate, BacklogSuggestAsk, Reject, Status, SuggestStarted, SuggestStatus
from gtm.modules.marketing_backlog import guidelines_api, todo_api
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/marketing-backlog", tags=["marketing-backlog"])
router.include_router(todo_api.router)  # the admin switches for My day as the to-do list
router.include_router(guidelines_api.router)  # house style and per-channel writing guidelines


async def _shown(session: DbSession, actor: CurrentActor, item: Item) -> BacklogItemDetail:
    view = await service.detail(session, actor, item)
    await approval.mark(session, actor, [view])
    return view


@router.get("/channels", response_model=list[BacklogChannel])
async def list_backlog_channels(session: DbSession, actor: CurrentActor) -> list[BacklogChannel]:
    """Every channel of the Marketing plan with who decides on it and what its backlog holds."""
    service.require_marketing(actor)
    return await ordering.channel_list(session, actor)


@router.get("/suggest-status", response_model=SuggestStatus)
async def get_suggest_status(session: DbSession, actor: CurrentActor) -> SuggestStatus:
    """Whether 'Suggest more' can be used: the Marketing agent's idea slot must be switched on in Settings."""
    service.require_marketing(actor)
    why = await intel.unavailable(session)
    return SuggestStatus(ready=why is None, message=why)


@router.post("/channels/{channel_id}/suggest", response_model=SuggestStarted, status_code=202)
async def ask_for_suggestions(channel_id: uuid.UUID, session: DbSession, actor: CurrentActor, ask: BacklogSuggestAsk | None = None) -> SuggestStarted:
    """'Suggest more': ask the Marketing agent for ideas for this channel (its owner, a Marketing head or an admin). The ideas arrive as Suggested items later; nothing is accepted for you. An optional body ``{theme, count}`` asks for ideas that serve your own theme."""
    service.require_marketing(actor)
    channel = await service.channel_of(session, channel_id)
    await service.require_manage(session, actor, channel)
    if (why := await intel.unavailable(session)) is not None:
        raise Conflict(why)
    if await intel.queue_for(session, channel, actor.user_id, utc_now_naive(), theme=ask.theme if ask else None, count=ask.count if ask else None) is None:
        raise Conflict("The Marketing agent is already working on ideas for this channel.")
    await session.commit()
    return SuggestStarted(queued=True, message="Asked the Marketing agent. Its ideas appear here as Suggested when it is done.")


@router.get("/items", response_model=list[BacklogItem])
async def list_backlog_items(session: DbSession, actor: CurrentActor, channel_id: uuid.UUID | None = None, status: Status | None = None, limit: int = Query(200, ge=1, le=500)) -> list[BacklogItem]:
    """The items, accepted ones oldest first (the next to be taken is on top), the rest newest first."""
    service.require_marketing(actor)
    query = select(Item)
    if channel_id:
        query = query.where(Item.channel_id == channel_id)
    if status:
        query = query.where(Item.status == status)
    order = (Item.accepted_at, Item.id) if status == "accepted" else (Item.updated_at.desc(), Item.id)
    views = await service.items(session, actor, list((await session.scalars(query.order_by(*order).limit(limit))).all()))
    await approval.mark(session, actor, views)
    return views


@router.post("/items", response_model=BacklogItemDetail, status_code=201)
async def add_backlog_item(body: BacklogItemCreate, session: DbSession, actor: CurrentActor) -> BacklogItemDetail:
    """A person adds an idea to a channel's backlog: it starts Accepted (the owner's own decision). A duplicate of anything in the backlog, rejected or posted is refused."""
    service.require_marketing(actor)
    channel = await service.channel_of(session, body.channel_id)
    now = utc_now_naive()
    item = await service.add_person(session, actor, channel, body.kind, body.model_dump(exclude={"channel_id", "kind"}), now)
    await fill_waiting.fill_agent_runs(session, now, item.channel_id)  # a waiting agent run (no theme step) takes the idea at once
    await fill_waiting.fill(session, now, item.channel_id)  # Pillar pages P1 (OFF)
    await session.commit()
    return await _shown(session, actor, item)


@router.get("/items/{item_id}", response_model=BacklogItemDetail)
async def get_backlog_item(item_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> BacklogItemDetail:
    service.require_marketing(actor)
    return await _shown(session, actor, await service.get(session, item_id))


@router.patch("/items/{item_id}", response_model=BacklogItemDetail)
async def change_backlog_item(item_id: uuid.UUID, body: BacklogItemChange, session: DbSession, actor: CurrentActor) -> BacklogItemDetail:
    service.require_marketing(actor)
    item = await service.get(session, item_id, for_update=True)
    await service.change(session, actor, item, body.model_dump(exclude_unset=True), utc_now_naive())
    await session.commit()
    return await _shown(session, actor, item)


@router.post("/items/{item_id}/accept", response_model=BacklogItemDetail)
async def accept_backlog_item(item_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> BacklogItemDetail:
    service.require_marketing(actor)
    item = await service.get(session, item_id, for_update=True)
    now = utc_now_naive()
    await (approval.request if await approval.needs_approval(session, item) else service.accept)(session, actor, item, now)  # the approval step (off by default) only applies to the agent's suggestions
    await fill_waiting.fill_agent_runs(session, now, item.channel_id)  # a waiting agent run (no theme step) takes the idea at once
    await fill_waiting.fill(session, now, item.channel_id)  # Pillar pages P1 (OFF): a run waiting for its theme takes the idea
    await session.commit()
    return await _shown(session, actor, item)


@router.post("/items/{item_id}/reject", response_model=BacklogItemDetail)
async def reject_backlog_item(item_id: uuid.UUID, body: Reject, session: DbSession, actor: CurrentActor) -> BacklogItemDetail:
    """Reject with a reason. The idea stays on file so the same one is not suggested again."""
    service.require_marketing(actor)
    item = await service.get(session, item_id, for_update=True)
    await service.reject(session, actor, item, body.reason, utc_now_naive())
    await session.commit()
    return await _shown(session, actor, item)


@router.post("/items/{item_id}/reopen", response_model=BacklogItemDetail)
async def reopen_backlog_item(item_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> BacklogItemDetail:
    service.require_marketing(actor)
    item = await service.get(session, item_id, for_update=True)
    if item.status == "accepted":  # Up next: an Accepted idea no run has taken goes back to To review
        await ordering.back_to_review(session, actor, item, utc_now_naive())
    else:
        await service.reopen(session, actor, item, utc_now_naive())
    await session.commit()
    return await _shown(session, actor, item)


@router.post("/items/{item_id}/move-up", response_model=BacklogItemDetail)
async def move_up_backlog_item(item_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> BacklogItemDetail:
    """Up next: put the idea one place higher (the top one feeds the next run). Owner, head or admin."""
    service.require_marketing(actor)
    item = await service.get(session, item_id, for_update=True)
    await ordering.move_up(session, actor, item, utc_now_naive())
    await session.commit()
    return await _shown(session, actor, item)


@router.post("/items/{item_id}/back-to-review", response_model=BacklogItemDetail)
async def back_to_review_backlog_item(item_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> BacklogItemDetail:
    """Up next: take an idea no run has taken back to To review. Owner, head or admin."""
    service.require_marketing(actor)
    item = await service.get(session, item_id, for_update=True)
    await ordering.back_to_review(session, actor, item, utc_now_naive())
    await session.commit()
    return await _shown(session, actor, item)


@router.get("/accept-step", response_model=AcceptStep)
async def get_accept_step(session: DbSession, actor: CurrentActor) -> AcceptStep:
    """The optional approval step for the agent's suggestions (off by default)."""
    service.require_marketing(actor)
    return await approval.view(session)


@router.put("/accept-step", response_model=AcceptStep)
async def put_accept_step(body: AcceptStepChange, session: DbSession, actor: CurrentActor) -> AcceptStep:
    """Admins only: switch the approval step on or off and name who approves (a person, or a role whose holder is named in Settings). Ideas people add never take it."""
    service.require_marketing(actor)
    if not actor.is_admin:
        raise Forbidden("Only an admin changes the approval step.")
    out = await approval.save(session, on=body.on, approver_id=body.approver_id, role=body.role)
    await session.commit()
    return out


@router.post("/items/{item_id}/approve", response_model=BacklogItemDetail)
async def approve_backlog_item(item_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> BacklogItemDetail:
    """The approver (or an admin) approves an agent suggestion the owner accepted: it becomes Accepted."""
    service.require_marketing(actor)
    item = await service.get(session, item_id, for_update=True)
    now = utc_now_naive()
    await approval.approve(session, actor, item, now)
    await fill_waiting.fill_agent_runs(session, now, item.channel_id)  # a waiting agent run (no theme step) takes the idea at once
    await fill_waiting.fill(session, now, item.channel_id)  # Pillar pages P1 (OFF)
    await session.commit()
    return await _shown(session, actor, item)


@router.post("/items/{item_id}/decline", response_model=BacklogItemDetail)
async def decline_backlog_item(item_id: uuid.UUID, body: Reject, session: DbSession, actor: CurrentActor) -> BacklogItemDetail:
    """The approver (or an admin) declines it, with a reason that is kept so the idea is not suggested again."""
    service.require_marketing(actor)
    item = await service.get(session, item_id, for_update=True)
    await approval.decline(session, actor, item, body.reason, utc_now_naive())
    await session.commit()
    return await _shown(session, actor, item)
