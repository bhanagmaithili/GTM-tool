"""The Data room's API: one read for the page, and the writes behind Add, Edit, Delete and Copy link."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from gtm.modules.library import service
from gtm.modules.library.schemas import ItemCreate, ItemFields, Library, LibraryItem, LinkInfo
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter(prefix="/library", tags=["library"])


@router.get("", response_model=Library)
async def get_library(session: DbSession, _actor: CurrentActor) -> Library:
    """Every item, with the categories and pipeline stages it's filed under."""
    return await service.library(session)


@router.post("/items", response_model=LibraryItem, status_code=201)
async def create_library_item(body: ItemCreate, session: DbSession, actor: CurrentActor) -> LibraryItem:
    """Add an item. Anyone on the team can in Sales, as in the classic Data room; in Partnerships admins only. The person who added it is recorded."""
    return await service.create(session, actor, body)


@router.patch("/items/{item_id}", response_model=LibraryItem)
async def update_library_item(item_id: uuid.UUID, body: ItemFields, session: DbSession, actor: CurrentActor) -> LibraryItem:
    """Change an item: only the fields sent change."""
    return await service.edit(session, actor, item_id, body)


@router.delete("/items/{item_id}", status_code=204)
async def delete_library_item(item_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    """Remove an item for everyone. It can't be undone."""
    await service.remove(session, actor, item_id)
    return Response(status_code=204)


@router.post("/items/{item_id}/used", status_code=204)
async def mark_library_item_used(item_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> Response:
    """Someone opened the item or copied its link."""
    await service.used(session, item_id)
    return Response(status_code=204)


@router.get("/link", response_model=LinkInfo)
async def inspect_library_link(url: Annotated[str, Query(min_length=1, max_length=2000)], session: DbSession, _actor: CurrentActor) -> LinkInfo:
    """What a pasted link is: its kind, how it previews, and the category it usually goes in."""
    return await service.inspect(session, url)
