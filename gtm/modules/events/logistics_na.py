"""Not Applicable: a section of an event's Logistics tab that does not apply to this event. It stays out of every count of what is left to do.

The rows already in the section are kept (nothing is deleted), so marking it back brings them back. An item inside a section can also be set to the
status ``not_needed`` (shown as "Not Applicable"); that status is treated as closed wherever the others are.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import logistics_service as service
from gtm.modules.events import logistics_tasks as tasks
from gtm.modules.events.models import EventRecord
from gtm.platform.errors import Unprocessable

SECTIONS = ("travel", "booth", "goodies", "shipments", "promotion", "onsite")
LABEL = "Not Applicable"


def of(event: EventRecord) -> frozenset[str]:
    return frozenset(event.logistics_not_applicable or ())


def applies(event: EventRecord, section: str) -> bool:
    return section not in of(event)


async def set_section(session: AsyncSession, event_id: uuid.UUID, section: str, not_applicable: bool, now: datetime) -> EventRecord:
    if section not in SECTIONS:
        raise Unprocessable(f"{section} isn't a logistics section.")
    event = await service.event_of(session, event_id)
    kept = [s for s in SECTIONS if s in (of(event) | {section} if not_applicable else of(event) - {section})]
    event.logistics_not_applicable = kept  # a new list, so the column notices the change
    await session.flush()
    await tasks.sync(session, event, now)  # an item of a Not Applicable section closes its task; marking it back raises it again
    return event
