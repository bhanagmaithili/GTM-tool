"""What AI writes for an account: the account brief, and who still needs an AI email draft.

Both are written by the classic app (``POST /api/v1/intelligence/{id}/brief``
and ``POST /api/v1/outreach/generate/{prospect}``, each one Claude call);
this module only reads what they left.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.platform.errors import NotFound
from gtm.platform.types import UtcDatetime

class AccountBrief(BaseModel):
    text: str = Field(description="Markdown: Snapshot, Why now, Who to engage, Angle for Beacon, Risks / gaps.")
    generated_at: UtcDatetime | None
    generated_by: str | None


def _when(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


async def account_brief(session: AsyncSession, account_id: uuid.UUID) -> AccountBrief | None:
    row = (
        await session.execute(
            select(AccountRecord.id, AccountRecord.enrichment_cache["account_brief"]).where(
                AccountRecord.id == account_id, AccountRecord.deleted_at.is_(None)
            )
        )
    ).first()
    if row is None:
        raise NotFound("This account doesn't exist or was deleted.")
    entry = row[1]
    text = str(entry.get("text") or "").strip() if isinstance(entry, dict) else ""
    if not text:
        return None
    return AccountBrief(text=text, generated_at=_when(entry.get("generated_at")), generated_by=entry.get("generated_by") or None)

