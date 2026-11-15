"""Hook points for later phases. Nothing here does anything yet."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events.models import EventRecord

Hook = Callable[[AsyncSession, EventRecord, datetime], Awaitable[None]]
# Event confirmed: P2/P3 register what builds the event's first account list. Empty now, so confirming changes nothing else.
ON_CONFIRMED: list[Hook] = []


async def event_confirmed(session: AsyncSession, event: EventRecord, now: datetime) -> None:
    for hook in ON_CONFIRMED:
        await hook(session, event, now)
