"""The watch list: who may read and change it, and the one rule for who answers a thread from a community."""
from __future__ import annotations

import uuid
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.community_cards import service as card_service
from gtm.modules.community_watch.models import CommunityWatchRecord as Watch
from gtm.modules.community_watch.schemas import CommunityWatchEntry, CommunityWatchList
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

ROLE_WORDS = {"named_answerer": "the named answerer", "product": "the product reviewer"}


def require_read(actor: Actor) -> None:
    card_service.require_marketing(actor)


def can_edit(actor: Actor) -> bool:
    return actor.is_admin or actor.role == "marketing_head"


def require_write(actor: Actor) -> None:
    require_read(actor)
    if not can_edit(actor):
        raise Forbidden("Only admins and the head of marketing change the watch list.")


def link(value: str) -> str:
    url = (value or "").strip()
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise Unprocessable("The community link must be a web link starting with http:// or https://.")
    return url


async def get(session: AsyncSession, watch_id: uuid.UUID) -> Watch:
    row = await session.get(Watch, watch_id)
    if row is None:
        raise NotFound("That community isn't on the list.")
    return row


async def need_answerer(session: AsyncSession, user_id: uuid.UUID) -> None:
    from gtm.modules.intent.reply_tasks import in_marketing

    if await in_marketing(session, user_id) is None:
        raise Unprocessable("Pick someone who is active and works in Marketing.")


async def answerer_of(session: AsyncSession, entry: Watch) -> uuid.UUID | None:
    """Who answers here: the person named, else whoever holds the role today; None when nobody is named."""
    if entry.answerer_user_id:
        return entry.answerer_user_id
    if entry.answerer_role:
        from gtm.modules.content import chains, roles

        return await roles.resolve(session, entry.answerer_role, holders=await chains.holders(session))
    return None


async def view(session: AsyncSession, actor: Actor) -> CommunityWatchList:
    rows = list(await session.scalars(select(Watch).order_by(Watch.active.desc(), Watch.name)))
    now = {r.id: await answerer_of(session, r) for r in rows}
    ids = {u for r in rows for u in (r.answerer_user_id, now[r.id]) if u}
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    ref = lambda uid: PersonRef(id=uid, name=people[uid].name) if uid in people else None  # noqa: E731
    return CommunityWatchList(can_edit=can_edit(actor), entries=[CommunityWatchEntry(
        id=r.id, name=r.name, kind=r.kind, url=r.url, keywords=r.keywords, answerer_role=r.answerer_role, answerer=ref(r.answerer_user_id), answerer_now=ref(now[r.id]),
        active=r.active, updated_at=r.updated_at) for r in rows])  # type: ignore[arg-type]  # fmt: skip


def keyword_lines(entry: Watch) -> list[str]:
    return [k.strip() for chunk in (entry.keywords or "").splitlines() for k in chunk.split(",") if k.strip()]


async def for_scout(session: AsyncSession) -> list[dict]:
    """What the scout is told to read: the active communities, with their topics. Empty means the audit's own plain watch text is used."""
    rows = await session.scalars(select(Watch).where(Watch.active.is_(True)).order_by(Watch.name))
    return [{"name": r.name, "kind": r.kind, "url": r.url, "keywords": keyword_lines(r)} for r in rows]
