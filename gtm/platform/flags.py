"""Feature flags that move pilot users onto rebuilt modules, then everyone."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Text, any_, func, literal, or_, select
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.auth import Actor
from gtm.platform.db import Base


class FeatureFlag(Base):
    __tablename__ = "feature_flags"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    description: Mapped[str] = mapped_column(Text, default="")
    enabled_for_all: Mapped[bool] = mapped_column(default=False)
    roles: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    user_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


async def enabled_flags(session: AsyncSession, actor: Actor) -> list[str]:
    stmt = (
        select(FeatureFlag.key)
        .where(
            or_(
                FeatureFlag.enabled_for_all,
                literal(actor.role) == any_(FeatureFlag.roles),
                literal(actor.user_id, UUID(as_uuid=True)) == any_(FeatureFlag.user_ids),
            )
        )
        .order_by(FeatureFlag.key)
    )
    return list((await session.scalars(stmt)).all())
