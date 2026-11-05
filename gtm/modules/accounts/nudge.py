"""Telling a rep about an account: it's been given to them, or someone wants them to look at it again, with what makes it worth a
look now (its high-intent title and latest signals). The bell links to the account. Once per account and rep for each
reason, so asking twice doesn't double up. Someone who has left gets nothing, and is named so the caller can say so.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Text, column, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform import workspace
from gtm.platform.identity import UserRecord

KIND = "account_nudge"
_bell = table(
    "notifications", column("id", UUID(as_uuid=True)), column("user_id", UUID(as_uuid=True)), column("type", String), column("title", String), column("body", Text),
    column("action_payload", JSONB), column("dedup_key", String), column("created_at", DateTime), column("updated_at", DateTime), column("workspace", String),
)  # fmt: skip


def why_now(intent_title: str | None, signals: list[str]) -> str:
    lines = [f"High intent: {intent_title}"] if intent_title else []
    lines += [f"- {signal}" for signal in signals]
    return "\n".join(lines) or "No new signal yet: it's worth a fresh look."


async def send(session: AsyncSession, user_id: uuid.UUID | None, company_id: uuid.UUID, title: str, body: str, now: datetime, *, dedupe: str) -> bool:
    """True when it went. Nobody, someone who has left, or a repeat of the same nudge, doesn't."""
    if user_id is None:
        return False
    person = await session.get(UserRecord, user_id)
    if person is None or not person.is_active:
        return False
    key = f"{dedupe}:{company_id}:{user_id}"
    if await session.scalar(select(_bell.c.id).where(_bell.c.user_id == user_id, _bell.c.dedup_key == key).limit(1)):
        return False
    await session.execute(_bell.insert().values(
        id=uuid.uuid4(), user_id=user_id, type=KIND, title=title[:300], body=body, action_payload={"company_id": str(company_id)}, dedup_key=key, created_at=now, updated_at=now, workspace=workspace.current(session),
    ))  # fmt: skip
    return True
