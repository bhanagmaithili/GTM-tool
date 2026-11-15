"""The Data room: reading the library, adding and editing items, and counting what gets used.

Open to everyone on the team in Sales, as the classic Data room was: anyone signed in adds, edits and
removes items, and the person who added one is recorded. In Partnerships it is edited only by admins
(Rakesh, 15 Nov 2026): the same writes, made from the Partnerships workspace or reaching a Partnerships
item, need an admin. Reading, opening and copying a link stay open to everyone.
"""
from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals import stages as deal_stages
from gtm.modules.library import links, scope
from gtm.modules.library.models import LibraryItemRecord
from gtm.modules.library.schemas import ItemCreate, ItemFields, Library, LibraryItem, LinkInfo, LibraryStage
from gtm.modules.library.vocabulary import ENTITY
from gtm.platform import picklists, workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.picklists import PicklistOption
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

MAX_ITEMS = 1000
Item = LibraryItemRecord


def view(item: Item, people: dict[uuid.UUID, str]) -> LibraryItem:
    link = links.inspect(item.url)
    creator = PersonRef(id=item.created_by_id, name=people[item.created_by_id]) if item.created_by_id in people else None
    return LibraryItem(
        id=item.id, title=item.title, url=item.url, preview_url=link.preview_url, kind=link.kind,
        thumbnail_url=item.thumbnail_url or link.thumbnail_url, category=item.category, description=item.description,
        stages=list(item.stages or []), tags=list(item.tags or []), internal=item.internal, pinned=item.pinned, scope=item.scope, motion=item.motion,
        from_drive=item.source == "drive", uses=item.uses,
        last_used_at=item.last_used_at, created_by=creator, created_at=item.created_at, updated_at=item.updated_at,
    )  # fmt: skip


async def people(session: AsyncSession, items: Sequence[Item]) -> dict[uuid.UUID, str]:
    ids = {item.created_by_id for item in items if item.created_by_id}
    if not ids:
        return {}
    return {row.id: row.name for row in await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))}


def _visible(session: AsyncSession) -> tuple[Any, ...]:
    """What the workspace the request works in may see: its own items and the shared ones, never one the Drive sync has dropped."""
    return (scope.seen_by(Item.scope, session), Item.removed_at.is_(None))


async def categories(session: AsyncSession) -> list[PicklistOption]:
    return await picklists.options(session, ENTITY, "category")


async def library(session: AsyncSession) -> Library:
    items = (await session.scalars(select(Item).where(*_visible(session)).order_by(Item.created_at, Item.id).limit(MAX_ITEMS))).all()
    pipeline = await deal_stages.load(session)
    names = await people(session, items)
    return Library(
        items=[view(item, names) for item in items], categories=await categories(session),
        stages=[LibraryStage(id=stage.id, label=stage.label, group=stage.group) for stage in pipeline.stages],
    )  # fmt: skip


async def _checked(session: AsyncSession, category: str | None, stages: list[str] | None, current: str | None = None) -> list[PicklistOption]:
    options = await categories(session)
    if category is not None and category != current and category not in {option.value for option in options}:
        raise Unprocessable("Pick one of the Data room's categories.")
    if stages:
        known = {stage.id for stage in (await deal_stages.load(session)).stages}
        if unknown := [stage for stage in stages if stage not in known]:
            raise Unprocessable(f"{', '.join(unknown)} isn't a stage in the pipeline.")
    return options


def _admins_only(session: AsyncSession, actor: Actor, *sides: str | None) -> None:
    """A write made from Partnerships, or one that touches a Partnerships item, is for admins. Sales' own items stay open to the team."""
    if not actor.is_admin and (workspace.current(session) == workspace.PARTNER or scope.PARTNER in sides):
        raise Forbidden("Only admins can change the Data room in Partnerships.")


async def create(session: AsyncSession, actor: Actor, body: ItemCreate) -> LibraryItem:
    options = await _checked(session, body.category, body.stages)
    side = scope.side_of(body.motion, body.scope or workspace.current(session))
    _admins_only(session, actor, side)
    internal = body.internal if body.internal is not None else body.category in picklists.with_flag(options, "internal")
    now = utc_now_naive()
    # An item starts on the side of the workspace it is added from, unless a motion or a choice says otherwise.
    item = Item(
        id=uuid.uuid4(), category=body.category, title=body.title, url=body.url, thumbnail_url=body.thumbnail_url, scope=side, motion=body.motion,
        description=body.description or None, stages=list(dict.fromkeys(body.stages or [])), tags=body.tags or [], internal=internal,
        pinned=bool(body.pinned), uses=0, created_by_id=actor.user_id, created_at=now, updated_at=now,
    )  # fmt: skip
    session.add(item)
    await session.commit()
    return view(item, {actor.user_id: actor.name})


async def _item(session: AsyncSession, item_id: uuid.UUID) -> Item:
    item = await session.get(Item, item_id)
    # An item the other workspace owns isn't here, so it can't be edited, counted or removed from this one.
    if item is None or item.removed_at is not None or not scope.visible_to(item.scope, session):
        raise NotFound("That item isn't in the Data room any more.")
    return item


async def edit(session: AsyncSession, actor: Actor, item_id: uuid.UUID, body: ItemFields) -> LibraryItem:
    item = await _item(session, item_id)
    sent = body.model_fields_set
    moved = scope.side_of(body.motion if "motion" in sent else item.motion, body.scope if "scope" in sent else item.scope) if ("scope" in sent or "motion" in sent) else None
    _admins_only(session, actor, item.scope, moved)
    await _checked(session, body.category if "category" in sent else None, body.stages if "stages" in sent else None, item.category)
    for field in ("title", "url", "category", "internal", "pinned"):
        if field in sent and getattr(body, field) is not None:
            setattr(item, field, getattr(body, field))
    if "description" in sent:
        item.description = body.description or None
    if "thumbnail_url" in sent:
        item.thumbnail_url = body.thumbnail_url
    if "stages" in sent:
        item.stages = list(dict.fromkeys(body.stages or []))
    if "tags" in sent:
        item.tags = body.tags or []
    if "motion" in sent:
        item.motion = body.motion
    if "scope" in sent or "motion" in sent:
        item.scope = scope.side_of(item.motion, body.scope if "scope" in sent else item.scope)
    item.updated_at = utc_now_naive()
    await session.commit()
    return view(item, await people(session, [item]))


async def remove(session: AsyncSession, actor: Actor, item_id: uuid.UUID) -> None:
    item = await _item(session, item_id)
    _admins_only(session, actor, item.scope)
    await session.delete(item)
    await session.commit()


async def used(session: AsyncSession, item_id: uuid.UUID) -> None:
    """Opened or copied: counts toward Most used, and doesn't change when it was last edited."""
    if not (await session.execute(update(Item).where(Item.id == item_id, *_visible(session)).values(uses=Item.uses + 1, last_used_at=func.now()))).rowcount:
        raise NotFound("That item isn't in the Data room any more.")
    await session.commit()


async def inspect(session: AsyncSession, url: str) -> LinkInfo:
    link = links.inspect(url)
    known = {option.value for option in await categories(session)}
    return LinkInfo(kind=link.kind, preview_url=link.preview_url, thumbnail_url=link.thumbnail_url, category=link.category if link.category in known else None)


def _like(word: str) -> str:
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


async def search(session: AsyncSession, *, query: str | None, stage: str | None, for_customer: bool, limit: int) -> list[LibraryItem]:
    """Items matching every word (title, description, tags or category), pinned and most used first."""
    statement = select(Item).where(*_visible(session))
    if for_customer:
        statement = statement.where(Item.internal.is_(False))
    if stage:
        statement = statement.where(Item.stages.any(stage))
    for word in (query or "").split()[:6]:
        like = _like(word)
        statement = statement.where(or_(Item.title.ilike(like, escape="\\"), Item.description.ilike(like, escape="\\"),
                                        func.array_to_string(Item.tags, " ").ilike(like, escape="\\"), Item.category.ilike(like, escape="\\")))  # fmt: skip
    items = (await session.scalars(statement.order_by(Item.pinned.desc(), Item.uses.desc(), Item.created_at.desc()).limit(limit))).all()
    names = await people(session, items)
    return [view(item, names) for item in items]
