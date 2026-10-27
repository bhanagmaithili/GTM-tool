"""Per-user preferences: what each person set up for themselves, on any device."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base

# Keys are namespaced by the screen they belong to, e.g. "prospects.list".
KEY_PATTERN = r"^[a-z][a-z0-9_.-]{1,99}$"
MAX_BYTES = 32_000


class UserPreference(Base):
    __tablename__ = "user_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


async def get_preference(session: AsyncSession, user_id: uuid.UUID, key: str) -> Any | None:
    row = await session.get(UserPreference, (user_id, key))
    return row.value if row else None


async def set_preference(session: AsyncSession, user_id: uuid.UUID, key: str, value: Any) -> None:
    now = datetime.now(timezone.utc)
    await session.execute(
        insert(UserPreference)
        .values(user_id=user_id, key=key, value=value, updated_at=now)
        .on_conflict_do_update(index_elements=["user_id", "key"], set_={"value": value, "updated_at": now})
    )
    await session.commit()
