"""The per-channel "new flow" flag: OFF for every channel until Raghav switches it on. Nothing in Content > Plan or Research reads a channel that is off.

Stored in the Marketing settings map (sourcing_settings.event_sweeps) under ``content_plan_new_flow`` as a list of channel names until the channel setup record (Phase 1 track A) holds it; then
only ``channels_on`` changes. A channel is matched by its name, case and spacing ignored, the same loose rule the plan uses.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from gtm.modules.sourcing.settings import load

KEY = "content_plan_new_flow"


def norm(channel: str | None) -> str:
    return " ".join((channel or "").lower().split())


async def channels_on(session: AsyncSession) -> set[str]:
    return {norm(c) for c in ((await load(session)).event_sweeps or {}).get(KEY) or [] if isinstance(c, str)}


async def is_on(session: AsyncSession, channel: str | None) -> bool:
    return bool(channel) and norm(channel) in await channels_on(session)


async def set_channel(session: AsyncSession, channel: str, on: bool) -> list[str]:
    row = await load(session)
    stored = dict(row.event_sweeps or {})
    names = [c for c in stored.get(KEY) or [] if isinstance(c, str) and norm(c) != norm(channel)]
    if on:
        names.append(channel.strip())
    stored[KEY] = sorted(names, key=norm)
    row.event_sweeps = stored
    flag_modified(row, "event_sweeps")
    await session.commit()
    return stored[KEY]
