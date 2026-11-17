"""The competitor names a mention is matched against. The battlecards list is read here; other lists (the claims library on the Marketing
train) register a reader with ``register`` so this module needs none of them."""
from __future__ import annotations

from collections.abc import Awaitable, Callable

from sqlalchemy import Boolean, String, column, select, table
from sqlalchemy.ext.asyncio import AsyncSession

_battlecards = table("battlecards", column("category", String), column("competitor", String), column("is_active", Boolean))

Reader = Callable[[AsyncSession], Awaitable[list[str]]]
_readers: list[Reader] = []


def register(reader: Reader) -> None:
    if reader not in _readers:
        _readers.append(reader)


async def from_battlecards(session: AsyncSession) -> list[str]:
    rows = await session.scalars(select(_battlecards.c.competitor).where(_battlecards.c.category == "competitor", _battlecards.c.competitor.is_not(None), _battlecards.c.is_active.is_(True)).distinct())
    return [name.strip() for name in rows if name and name.strip()]


register(from_battlecards)


async def names(session: AsyncSession) -> list[str]:
    """Every registered reader's names, spelled once (first spelling wins)."""
    seen: dict[str, str] = {}
    for reader in _readers:
        for name in await reader(session):
            seen.setdefault(name.lower(), name)
    return sorted(seen.values())
