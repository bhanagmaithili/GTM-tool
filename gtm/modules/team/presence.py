"""Who is in the CRM: active (using it now), idle (signed in with the app open, but nothing done for a while) or
inactive (not in the app, with when they were last seen).

The app sends a heartbeat every minute while any tab is open, saying whether the person did anything in the last few
minutes. Browsers slow background tabs to about a minute, so "open" allows a few minutes' grace.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import DateTime, column, select, table
from sqlalchemy.dialects.postgresql import UUID, insert
from sqlalchemy.ext.asyncio import AsyncSession

State = Literal["active", "idle", "inactive", "never"]
OPEN_WITHIN = timedelta(minutes=3)  # a heartbeat this recent means the app is open
ACTIVE_WITHIN = timedelta(minutes=5)  # and something done this recently means they're using it

presence = table("user_presence", column("user_id", UUID), column("last_seen_at", DateTime(timezone=True)), column("last_active_at", DateTime(timezone=True)))


async def beat(session: AsyncSession, user_id: uuid.UUID, active: bool, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    values = {"user_id": user_id, "last_seen_at": now, **({"last_active_at": now} if active else {})}
    stmt = insert(presence).values(**values)
    await session.execute(stmt.on_conflict_do_update(index_elements=["user_id"], set_={k: v for k, v in values.items() if k != "user_id"}))
    await session.commit()


def state_of(last_seen: datetime | None, last_active: datetime | None, now: datetime) -> State:
    if last_seen is None:
        return "never"
    if now - last_seen > OPEN_WITHIN:
        return "inactive"
    return "active" if last_active is not None and now - last_active <= ACTIVE_WITHIN else "idle"


async def everyone(session: AsyncSession, now: datetime | None = None) -> dict[uuid.UUID, tuple[State, datetime | None, datetime | None]]:
    now = now or datetime.now(UTC)
    rows = (await session.execute(select(presence))).all()
    return {r.user_id: (state_of(r.last_seen_at, r.last_active_at, now), r.last_seen_at, r.last_active_at) for r in rows}
