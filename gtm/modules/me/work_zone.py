"""The time zone a rep works in: when their nightly batch of drafts is written and where their daily sending room turns over (R3, 14 Nov).

Unset means the workspace's zone, as it always was. The screens' "today" stays on the browser's time; this only moves the nightly batch and the day boundary of the rep's caps.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord

# The zones the selector names plainly; any other IANA name is accepted through "Other".
FRIENDLY: tuple[tuple[str, str], ...] = (
    ("America/Los_Angeles", "PST (Pacific)"),
    ("America/Denver", "MST (Mountain)"),
    ("America/Chicago", "CST (Central)"),
    ("America/New_York", "EST (Eastern)"),
    ("Europe/London", "GMT (London)"),
    ("Asia/Kolkata", "IST (India)"),
)
MAX_LENGTH = 64


def validated(name: str | None) -> str | None:
    """The IANA name as given, or None to clear the setting. Anything ZoneInfo does not know is refused."""
    if name is None or not name.strip():
        return None
    name = name.strip()
    if len(name) > MAX_LENGTH or name.startswith(("/", ".")) or ".." in name:
        raise Unprocessable("That is not a time zone we know.")
    try:
        return ZoneInfo(name).key
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise Unprocessable("That is not a time zone we know.") from None


async def of_rep(session: AsyncSession, rep_id: uuid.UUID | None) -> str | None:
    return await session.scalar(select(UserRecord.work_timezone).where(UserRecord.id == rep_id)) if rep_id else None


async def of_reps(session: AsyncSession, rep_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    """Only the reps who have set one."""
    ids = {rep for rep in rep_ids if rep}
    if not ids:
        return {}
    rows = await session.execute(select(UserRecord.id, UserRecord.work_timezone).where(UserRecord.id.in_(ids), UserRecord.work_timezone.is_not(None)))
    return {rep: name for rep, name in rows.all()}


async def all_set(session: AsyncSession) -> dict[uuid.UUID, str]:
    """Every rep who has set one: the nightly batch asks once a minute."""
    rows = await session.execute(select(UserRecord.id, UserRecord.work_timezone).where(UserRecord.work_timezone.is_not(None), UserRecord.is_active.is_(True)))
    return {rep: name for rep, name in rows.all()}
