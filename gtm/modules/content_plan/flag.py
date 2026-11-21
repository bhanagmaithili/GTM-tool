"""The per-channel "new flow" flag: it is the channel's own ``new_flow`` switch (``mp_channel.new_flow``, set from Workflows > Channels), OFF for every channel until Raghav switches it on. Nothing in Content > Plan
or Research reads a channel that is off.

A channel is matched by its name, case, spacing and a trailing count such as "(5)" ignored, the same loose rule the plan uses to tie a sequence's channel name to its channel.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import channel_types, program_match
from gtm.modules.marketing_plan.models import ChannelRecord


def norm(channel: str | None) -> str:
    return program_match.channel_key(channel, loose=True)


async def channels_on(session: AsyncSession) -> set[str]:
    """The keys of the channels on the new flow: each by its plan name AND by the name people see (the registry's), so a channel is found whichever of the two a caller holds (the Plan dropdown shows the second)."""
    names = (await session.scalars(select(ChannelRecord.name).where(ChannelRecord.new_flow.is_(True)))).all()
    return {norm(name) for name in names} | {norm(display(name)) for name in names}


def display(name: str | None) -> str | None:
    """The name people see for a plan channel name: the registry (spec) name, so the plan's own extra words such as "(6 sequences)" never show; the plan name when the registry has no match."""
    entry = channel_types.entry_of(name)
    return entry.name if entry else name


async def shown_names(session: AsyncSession) -> dict[str, str]:
    """Normalised channel name -> the name people see (a slot with no sequence only holds the key)."""
    names = (await session.scalars(select(ChannelRecord.name))).all()
    return {**{norm(display(n)): display(n) or n for n in names}, **{norm(n): display(n) or n for n in names}}  # by the plan name and by the displayed name (a slot's key may be either)


async def is_on(session: AsyncSession, channel: str | None) -> bool:
    return bool(channel) and norm(channel) in await channels_on(session)


async def channel_of(session: AsyncSession, name: str | None) -> ChannelRecord | None:
    """The channel record a sequence's channel name stands for."""
    if not name:
        return None
    records = (await session.scalars(select(ChannelRecord).order_by(ChannelRecord.sort_order, ChannelRecord.name))).all()
    wanted = norm(name)
    return next((c for c in records if norm(c.name) == wanted), None) or next((c for c in records if norm(display(c.name)) == wanted), None)  # by the plan's own name, else by the name people see
