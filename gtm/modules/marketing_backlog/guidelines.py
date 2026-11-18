"""Writing guidelines for the agents (item 5): a HOUSE STYLE for all of Marketing and a per-channel WRITING GUIDELINE, plain text each, kept in the Marketing settings blob (the database record behind Settings; no screen) (``marketing.writing_guidelines``, no migration).

Blob: {"on": bool, "house_editors": [user id, ...], "house_style": {text, by, at}, "channels": {<plan channel id>: {text, by, at}}}. ``by`` is a user id and ``at`` a UTC ISO time, both stamped here from the actor, never from the request.
Who edits: the house style by the people on ``house_editors`` (a list an admin keeps; no names are in code) and by admins; a channel's guideline by its owner, a Marketing head or an admin (``service.can_manage``).

OFF by default (``on``): switched off, nothing is sent. Switched on, a request to Studio carries ``house_style`` and ``channel_guidelines`` (each only when it has text) plus ``guidelines_note``: approved facts, client
permissions and competitor claims stay HARD LIMITS and win over any style. Nothing here sends, posts or publishes; the words only go inside requests the CRM already makes.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_backlog import service, theme
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

KEY = "marketing.writing_guidelines"
MAX_CHARS = 4000
NOTE = "House style and channel guidelines say how to write. Approved facts, client permissions and competitor claims are hard limits and win over any style."


async def _blob(session: AsyncSession) -> dict[str, Any]:
    return dict(((await load_settings(session)).event_sweeps or {}).get(KEY) or {})


async def _save(session: AsyncSession, blob: dict[str, Any]) -> None:
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), KEY: blob}


async def switch_on(session: AsyncSession) -> bool:
    return bool((await _blob(session)).get("on"))


async def set_on(session: AsyncSession, on: bool) -> None:
    await _save(session, {**await _blob(session), "on": on})


def _ids(raw: Any) -> list[uuid.UUID]:
    out: list[uuid.UUID] = []
    for value in raw or []:
        try:
            out.append(uuid.UUID(str(value)))
        except ValueError:
            continue
    return out


async def editors(session: AsyncSession) -> list[uuid.UUID]:
    """The people (besides admins) who edit the house style, as an admin set them."""
    return _ids((await _blob(session)).get("house_editors"))


async def set_editors(session: AsyncSession, user_ids: list[uuid.UUID]) -> None:
    known = set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_(user_ids)))).all()) if user_ids else set()
    await _save(session, {**await _blob(session), "house_editors": [str(u) for u in dict.fromkeys(user_ids) if u in known]})


async def can_edit_house(session: AsyncSession, actor: Actor) -> bool:
    return actor.is_admin or actor.user_id in await editors(session)


def _clean(text: str | None) -> str:
    text = (text or "").strip()
    if len(text) > MAX_CHARS:
        raise Unprocessable(f"Keep this to {MAX_CHARS} characters or fewer.")
    return text


def _stamp(actor: Actor, text: str) -> dict[str, Any]:
    return {"text": text, "by": str(actor.user_id), "at": utc_now_naive().isoformat()}


async def house_style(session: AsyncSession) -> dict[str, Any]:
    return dict((await _blob(session)).get("house_style") or {})


async def channel_entry(session: AsyncSession, channel_id: uuid.UUID) -> dict[str, Any]:
    return dict(((await _blob(session)).get("channels") or {}).get(str(channel_id)) or {})


async def set_house_style(session: AsyncSession, actor: Actor, text: str | None) -> dict[str, Any]:
    if not await can_edit_house(session, actor):
        raise Forbidden("Only the house style editors and admins change the house style.")
    entry = _stamp(actor, _clean(text))
    await _save(session, {**await _blob(session), "house_style": entry})
    return entry


async def set_channel(session: AsyncSession, actor: Actor, channel: ChannelRecord, text: str | None) -> dict[str, Any]:
    await service.require_manage(session, actor, channel)
    entry = _stamp(actor, _clean(text))
    blob = await _blob(session)
    await _save(session, {**blob, "channels": {**(blob.get("channels") or {}), str(channel.id): entry}})
    return entry


async def names(session: AsyncSession, entries: list[dict[str, Any]]) -> dict[str, str]:
    """The names of the people who last edited, by id string."""
    ids = _ids([e.get("by") for e in entries])
    rows = (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all() if ids else []
    return {str(u.id): u.name for u in rows}


async def for_request(session: AsyncSession, *, channel: ChannelRecord | None = None, channel_text: str | None = None, program: str | None = None) -> dict[str, Any]:
    """The additive keys a Studio request carries: ``house_style`` and ``channel_guidelines`` (each only when written) and ``guidelines_note``. Empty while the switch is off or nothing is written.
    The channel is the plan channel itself, or the one a sequence's channel text names (loosely, like the backlog does)."""
    blob = await _blob(session)
    if not blob.get("on"):
        return {}
    channel = channel or (await theme.channel_for(session, channel_text, program) if channel_text else None)
    house = ((blob.get("house_style") or {}).get("text") or "").strip()
    own = (((blob.get("channels") or {}).get(str(channel.id)) or {}).get("text") or "").strip() if channel is not None else ""
    out: dict[str, Any] = {}
    if house:
        out["house_style"] = house
    if own:
        out["channel_guidelines"] = own
    return {**out, "guidelines_note": NOTE} if out else {}
