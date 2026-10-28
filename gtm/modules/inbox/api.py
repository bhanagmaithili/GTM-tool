"""Someone's own inbox: list it by box, and mark items read, done, back, or snoozed. View-as only reads."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Query, Response

from gtm.modules.inbox import service
from gtm.modules.inbox.schemas import InboxBox, InboxCounts, InboxPage, Snooze
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, NotFound, Unprocessable

router = APIRouter(prefix="/inbox", tags=["inbox"])


def _writable(actor: Actor) -> None:
    if actor.impersonated_by:
        raise Forbidden("Viewing as someone else is read-only.")


async def _change(session: DbSession, actor: Actor, item_id: uuid.UUID, **values) -> Response:
    _writable(actor)
    if not await service.change(session, actor.user_id, item_id, **values):
        raise NotFound("That item isn't in your inbox.")
    return Response(status_code=204)


@router.get("", response_model=InboxPage)
async def get_inbox(session: DbSession, actor: CurrentActor, box: InboxBox = Query("action")) -> InboxPage:
    # Someone's inbox is private: an admin viewing as them sees it empty.
    if actor.impersonated_by:
        return InboxPage(items=[], counts=InboxCounts(action=0, updates=0, snoozed=0))
    return await service.page(session, actor.user_id, box)


@router.get("/counts", response_model=InboxCounts)
async def get_inbox_counts(session: DbSession, actor: CurrentActor) -> InboxCounts:
    if actor.impersonated_by:
        return InboxCounts(action=0, updates=0, snoozed=0)
    return await service.counts(session, actor.user_id)


@router.post("/{item_id}/read", status_code=204)
async def read_item(item_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    return await _change(session, actor, item_id, read_at=service.naive_now())


@router.post("/{item_id}/done", status_code=204)
async def finish_item(item_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    now = service.naive_now()
    return await _change(session, actor, item_id, dismissed_at=now, read_at=now, snoozed_until=None)


@router.post("/{item_id}/restore", status_code=204)
async def restore_item(item_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    return await _change(session, actor, item_id, dismissed_at=None)


@router.post("/{item_id}/snooze", status_code=204)
async def snooze_item(item_id: uuid.UUID, body: Snooze, session: DbSession, actor: CurrentActor) -> Response:
    if body.until <= datetime.now(UTC):
        raise Unprocessable("Pick a time in the future.")
    return await _change(session, actor, item_id, snoozed_until=body.until, read_at=None, dismissed_at=None)


@router.post("/read-all", response_model=InboxCounts)
async def read_everything(session: DbSession, actor: CurrentActor, box: InboxBox = Query("updates")) -> InboxCounts:
    _writable(actor)
    await service.read_all(session, actor.user_id, box)
    return await service.counts(session, actor.user_id)
