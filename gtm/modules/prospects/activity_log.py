"""Main's prospect activity log (``contact_audit_log``, alembic 154), read by the rebuilt history.

The classic app writes it from SQLAlchemy events on its Contact model (app/services/contact_audit.py),
so it sees classic ORM writes only. What it keeps that ``audit_log`` can't: how a change was made
("via": upload, bulk, assignment, marketing, system), notes, the name of a prospect it deleted, and
one backfilled "Added" per prospect that existed when it started, naming the uploader where known.
gtm only reads it, and maps just the columns it uses.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String, Text, and_, literal_column, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts.models import AccountRecord
from gtm.platform.db import Base

# The id of the transaction that inserted the row; see gtm.modules.prospects.history.
TX = literal_column("contact_audit_log.xmin::text")


class ActivityLogRecord(Base):
    __tablename__ = "contact_audit_log"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    contact_id: Mapped[uuid.UUID]
    contact_name: Mapped[str | None] = mapped_column(String)
    company_id: Mapped[uuid.UUID | None]
    actor_id: Mapped[uuid.UUID | None]
    # Text, so an entry still reads right without a teammate to link (a backfilled uploader).
    actor_name: Mapped[str | None] = mapped_column(String)
    # added | edited | assigned | status | tags | marketing | deleted | note
    action: Mapped[str] = mapped_column(String)
    summary: Mapped[str] = mapped_column(Text)
    # [{"field": "phone", "label": "Phone", "from": "...", "to": "..."}]; owners and accounts by name.
    changes: Mapped[Any] = mapped_column(JSONB)
    via: Mapped[str | None] = mapped_column(String)
    # Naive UTC, from the writer's clock.
    created_at: Mapped[datetime] = mapped_column(DateTime)


async def for_prospect(session: AsyncSession, prospect_id: uuid.UUID, *, limit: int) -> list[tuple[ActivityLogRecord, str]]:
    """The prospect's entries, newest first, each with the transaction that wrote it."""
    rows = await session.execute(
        select(ActivityLogRecord, TX)
        .where(ActivityLogRecord.contact_id == prospect_id)
        .order_by(ActivityLogRecord.created_at.desc(), ActivityLogRecord.id)
        .limit(limit)
    )
    return [(record, tx) for record, tx in rows.all()]


async def kept_whole(session: AsyncSession, prospect_id: uuid.UUID) -> list[tuple[ActivityLogRecord, str]]:
    """Notes and the "Added" entry, however old: only main's log has them, so no page cut-off may drop them."""
    rows = await session.execute(
        select(ActivityLogRecord, TX)
        .where(ActivityLogRecord.contact_id == prospect_id, ActivityLogRecord.action.in_(("note", "added")))
        .order_by(ActivityLogRecord.created_at.desc(), ActivityLogRecord.id)
    )
    return [(record, tx) for record, tx in rows.all()]


def _like(word: str) -> str:
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


async def deleted(session: AsyncSession, *, q: str | None, limit: int) -> list[tuple[ActivityLogRecord, str | None]]:
    """Prospects the classic delete paths removed, newest first, with their account's name.

    Every word of ``q`` must appear in the prospect's or the account's name.
    """
    stmt = (
        select(ActivityLogRecord, AccountRecord.name)
        .outerjoin(AccountRecord, AccountRecord.id == ActivityLogRecord.company_id)
        .where(ActivityLogRecord.action == "deleted")
    )
    words = (q or "").split()
    if words:
        stmt = stmt.where(and_(*[
            or_(ActivityLogRecord.contact_name.ilike(_like(word), escape="\\"), AccountRecord.name.ilike(_like(word), escape="\\"))
            for word in words
        ]))  # fmt: skip
    rows = await session.execute(stmt.order_by(ActivityLogRecord.created_at.desc(), ActivityLogRecord.id).limit(limit))
    return [(record, account) for record, account in rows.all()]
