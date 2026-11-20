"""The lead forms pull's start point: a real run NEVER imports a response submitted before it.

The cursor lives in the tool's own settings row (key ``pull_since``, an ISO time in UTC; it is not a field of the card, so it is never shown or typed). The first real run finds none, sets it to that moment and imports nothing:
the pull is 'from now on', and what came before was backfilled from the sheets. Every later real run reads responses submitted since the cursor minus an hour (the overlap is safe: a response already in the inbox is never added
twice, it is keyed on LinkedIn's response id) and then moves the cursor to when the run started. A run that fails, or that finds the pull switch off, leaves the cursor where it was, so nothing in between is skipped.
A dry run never touches it.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.tool_sync.models import ToolConnection

TOOL = "linkedin_leads"
KEY = "pull_since"
OVERLAP = timedelta(hours=1)


async def read(session: AsyncSession) -> datetime | None:
    row = await session.get(ToolConnection, TOOL)
    given = str((row.settings if row else {}).get(KEY) or "")
    try:
        moment = datetime.fromisoformat(given) if given else None
    except ValueError:
        return None
    return moment.replace(tzinfo=UTC) if moment and moment.tzinfo is None else moment


async def write(session: AsyncSession, moment: datetime) -> None:
    row = await session.get(ToolConnection, TOOL)
    if row is None:
        row = ToolConnection(tool=TOOL, enabled=False, settings={})
        session.add(row)
    row.settings = {**(row.settings or {}), KEY: moment.astimezone(UTC).isoformat()}  # a new dict, so the change is seen
    await session.flush()
