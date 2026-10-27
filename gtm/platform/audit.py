"""Row-level audit history.

A database trigger (``gtm_audit_row``) records every insert, change and delete
on audited tables, whichever code made it, so the legacy app's writes are
captured during the migration too. gtm services call ``bind_actor`` before
writing so the trigger can record who acted; legacy writes have no actor.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, String, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.platform.db import Base


class AuditEntry(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    table_name: Mapped[str] = mapped_column(String)
    row_id: Mapped[uuid.UUID]
    action: Mapped[str] = mapped_column(String)
    changes: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    actor_id: Mapped[uuid.UUID | None]
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


async def bind_actor(session: AsyncSession, actor_id: uuid.UUID) -> None:
    """Tag the current transaction with the acting user for the audit trigger."""
    await session.execute(
        text("SELECT set_config('gtm.actor_id', :actor_id, true)"),
        {"actor_id": str(actor_id)},
    )


async def history(
    session: AsyncSession, table_name: str, row_id: uuid.UUID, *, limit: int = 50
) -> list[AuditEntry]:
    stmt = (
        select(AuditEntry)
        .where(AuditEntry.table_name == table_name, AuditEntry.row_id == row_id)
        .order_by(AuditEntry.occurred_at.desc(), AuditEntry.id.desc())
        .limit(limit)
    )
    return list((await session.scalars(stmt)).all())
