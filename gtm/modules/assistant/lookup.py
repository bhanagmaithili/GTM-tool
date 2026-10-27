"""Turning what people say into ids: "me", "Mahesh", "POC WIP", "this week"."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals import stages as deal_stages
from gtm.platform.errors import BadRequest
from gtm.platform.identity import UserRecord


async def person(session: AsyncSession, me: uuid.UUID, who: str | None) -> uuid.UUID | None:
    """A teammate from "me", an id, or a (partial) name or email. None means anyone."""
    text = (who or "").strip()
    if not text or text.lower() in {"anyone", "everyone", "all", "team"}:
        return None
    if text.lower() in {"me", "mine", "myself", "i"}:
        return me
    try:
        return uuid.UUID(text)
    except ValueError:
        pass
    rows = (await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.email).where(UserRecord.is_active.is_(True)))).all()
    lowered = text.lower()
    exact = [row for row in rows if (row.name or "").lower() == lowered or (row.email or "").lower() == lowered]
    partial = exact or [row for row in rows if lowered in (row.name or "").lower() or lowered in (row.email or "").lower()]
    if len(partial) == 1:
        return partial[0].id
    if not partial:
        raise BadRequest(f"No active teammate matches “{text}”. Use list_team to see who's on the team.")
    names = ", ".join(row.name for row in partial[:6])
    raise BadRequest(f"“{text}” matches several people: {names}. Ask which one, or pass their id.")


async def stages(session: AsyncSession, wanted: list[str]) -> tuple[str, ...]:
    """Deal stage ids from ids or labels ("POC WIP", "poc_wip")."""
    if not wanted:
        return ()
    settings = await deal_stages.load(session)
    by_key = {stage.id: stage.id for stage in settings.stages} | {stage.label.lower(): stage.id for stage in settings.stages}
    found, unknown = [], []
    for value in wanted:
        stage_id = by_key.get(value.strip()) or by_key.get(value.strip().lower())
        (found if stage_id else unknown).append(stage_id or value)
    if unknown:
        known = ", ".join(f"{stage.label} ({stage.id})" for stage in settings.stages)
        raise BadRequest(f"Unknown stage {', '.join(unknown)}. The stages are: {known}.")
    return tuple(found)


def local_now(tz: str) -> datetime:
    try:
        return datetime.now(ZoneInfo(tz))
    except Exception:  # noqa: BLE001 - an unknown zone falls back to UTC
        return datetime.now(UTC)


def window(tz: str, name: str) -> tuple[datetime, datetime]:
    """A named window in the person's time zone, as UTC datetimes without tzinfo (how the tables store them)."""
    now = local_now(tz)
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    spans = {
        "today": (start_of_day, start_of_day + timedelta(days=1)),
        "tomorrow": (start_of_day + timedelta(days=1), start_of_day + timedelta(days=2)),
        "this_week": (start_of_day - timedelta(days=start_of_day.weekday()), start_of_day - timedelta(days=start_of_day.weekday()) + timedelta(days=7)),
        "next_7_days": (now, now + timedelta(days=7)),
        "last_7_days": (now - timedelta(days=7), now),
        "last_30_days": (now - timedelta(days=30), now),
    }
    start, end = spans[name]
    return start.astimezone(UTC).replace(tzinfo=None), end.astimezone(UTC).replace(tzinfo=None)
