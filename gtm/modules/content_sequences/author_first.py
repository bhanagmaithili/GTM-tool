"""Pillar pages P0: an agent's draft lands with its AUTHOR first (draft, owned by them) instead of going straight to its approver.

The author reads it, edits it or types their own over it, then presses Send for review, which is what starts the kind's approval chain (content.chains.start).
Off by default: switched off, the agent's draft goes to the approver exactly as before. The setting sits in the Marketing settings map (no migration)."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sourcing.settings import load as load_settings

KEY = "content_author_reviews_agent_draft"
DEFAULT_KINDS = ["page"]  # Channel 1 (Pillar pages) only


async def _stored(session: AsyncSession) -> dict:
    return dict(((await load_settings(session)).event_sweeps or {}).get(KEY) or {})


async def switch_on(session: AsyncSession) -> bool:
    return bool((await _stored(session)).get("on"))


async def applies(session: AsyncSession, kind: str | None) -> bool:
    stored = await _stored(session)
    return bool(stored.get("on")) and (kind or "") in (stored.get("kinds") or DEFAULT_KINDS)


async def set_on(session: AsyncSession, on: bool) -> None:
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), KEY: {"on": on, "kinds": (await _stored(session)).get("kinds") or DEFAULT_KINDS}}


READ_FIRST = "Drafted by the agent. Read it, edit it or replace it with your own, then Send for review. It goes on to the approval steps only when you send it."
