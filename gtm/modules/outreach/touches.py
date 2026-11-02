"""Writing an email to the timeline, as every other touch is, so the context API and Zippy see it."""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import String, Text, column, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

activities = table(
    "activities", column("id", UUID(as_uuid=True)), column("type", String), column("medium", String), column("source", String), column("content", Text), column("created_at"), column("created_by_id", UUID(as_uuid=True)), column("contact_id", UUID(as_uuid=True)), column("metadata", JSONB),
    column("email_message_id", String), column("email_subject", String), column("email_from", String), column("email_to", Text), column("external_source", String),
)  # fmt: skip


# Where a mail client starts quoting: "On ... wrote:", which can wrap onto a second line, ">" lines, or a forwarded header. Most email is stored with \r\n line ends.
_QUOTED = re.compile(r"^(?:>|on\b.{0,200}?\bwrote:[ \t\r]*$|-{2,}\s*original message|from:\s)", re.IGNORECASE | re.MULTILINE | re.DOTALL)


def own_words(text: str | None) -> str:
    """What they wrote themselves, without the email they're answering. All of it if that's all there is."""
    whole = (text or "").strip()
    found = _QUOTED.search(whole)
    return (whole[: found.start()].strip() if found else whole) or whole


async def already_logged(session: AsyncSession, message_id: str | None) -> bool:
    if not message_id:
        return False
    return await session.scalar(select(activities.c.id).where(activities.c.email_message_id == message_id).limit(1)) is not None


async def log_email(
    session: AsyncSession, *, contact_id: uuid.UUID, by: uuid.UUID | None, source: str, content: str | None, subject: str | None, sender: str | None, to: str | None, message_id: str | None, metadata: dict[str, Any], now: datetime,
) -> uuid.UUID:  # fmt: skip
    activity_id = uuid.uuid4()
    await session.execute(activities.insert().values(
        id=activity_id, type="email", medium="email", source=source, content=content, created_at=now, created_by_id=by, contact_id=contact_id, metadata=metadata, email_message_id=message_id, email_subject=subject, email_from=sender, email_to=to, external_source="gmail",
    ))  # fmt: skip
    return activity_id
