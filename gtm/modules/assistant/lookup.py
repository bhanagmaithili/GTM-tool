"""Turning what people say into ids: "me", "Mahesh", "POC WIP", "this week"."""
from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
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


def matches(column: Any, term: str) -> Any:
    """A name in any case and with any punctuation: "dayforce" finds "Day-Force, Inc."."""
    squeezed = re.sub(r"[^a-z0-9]", "", term.lower())
    plain = column.icontains(term.strip(), autoescape=True)
    if len(squeezed) < 2:
        return plain
    return or_(plain, func.regexp_replace(func.lower(column), "[^a-z0-9]", "", "g").contains(squeezed, autoescape=True))


async def companies_named(session: AsyncSession, term: str) -> tuple[set[uuid.UUID], set[str]]:
    """Accounts a name or domain means, with their domains. A merged account's old name leads to the one it became: "CSOD" finds Cornerstone OnDemand."""
    a = AccountRecord
    rows = (await session.execute(select(a.id, a.merged_into_id).where(or_(matches(a.name, term), a.domain.icontains(term.strip(), autoescape=True))))).all()
    ids = {value for row in rows for value in (row.id, row.merged_into_id) if value}
    if not ids:
        return set(), set()
    found = (await session.execute(select(a.domain, a.additional_domains).where(a.id.in_(ids)))).all()
    domains = {str(domain).strip().lower() for row in found for domain in [row.domain, *(row.additional_domains or [])] if domain}
    return ids, domains


def local_now(tz: str) -> datetime:
    try:
        return datetime.now(ZoneInfo(tz))
    except Exception:  # noqa: BLE001 - an unknown zone falls back to UTC
        return datetime.now(UTC)


def local_time(at: datetime | None, tz: str) -> str | None:
    """A stored time as the person reads it: "Thu 05 Nov 2026, 14:30"."""
    if at is None:
        return None
    return at.replace(tzinfo=at.tzinfo or UTC).astimezone(local_now(tz).tzinfo).strftime("%a %d %b %Y, %H:%M")


def day_start(day: date, tz: str) -> datetime:
    """The start of a day in the person's time zone, as a UTC datetime without tzinfo (how the tables store them)."""
    return datetime.combine(day, time.min, tzinfo=local_now(tz).tzinfo).astimezone(UTC).replace(tzinfo=None)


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
