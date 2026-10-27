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
from sqlalchemy import String, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach.prospect import stop_reason
from gtm.platform.errors import NotFound
from gtm.platform.types import UtcDatetime

_contacts = table(
    "contacts",
    column("id", UUID), column("company_id", UUID), column("first_name", String), column("last_name", String),
    column("title", String), column("persona", String), column("email", String), column("call_disposition", String),
    column("account_status", String), column("sequence_status", String), column("instantly_status", String),
    column("linkedin_status", String), column("created_at"),
)  # fmt: skip
_sequences = table(
    "outreach_sequences",
    column("contact_id", UUID), column("status", String), column("instantly_campaign_id", String), column("launched_at"),
)  # fmt: skip

# The classic launch sends only sequences that haven't gone out (app/api/v1/endpoints/outreach.py).
_SENT = {"launched", "sent", "replied", "completed", "meeting_booked"}


class AccountBrief(BaseModel):
    text: str = Field(description="Markdown: Snapshot, Why now, Who to engage, Angle for Beacon, Risks / gaps.")
    generated_at: UtcDatetime | None
    generated_by: str | None


class DraftCandidate(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    persona: str | None
    has_email: bool


class AccountAiOutreach(BaseModel):
    to_draft: list[DraftCandidate] = Field(description="Prospects with no AI sequence yet who may still be contacted.")
    ready: int = Field(description="Drafted, not sent, with an email: what Launch email campaign sends.")
    launched: int
    stopped: int = Field(description="Do not contact, unsubscribed, bounced, not interested or meeting booked.")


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


async def ai_outreach(session: AsyncSession, account_id: uuid.UUID) -> AccountAiOutreach:
    exists = await session.scalar(select(AccountRecord.id).where(AccountRecord.id == account_id, AccountRecord.deleted_at.is_(None)))
    if exists is None:
        raise NotFound("This account doesn't exist or was deleted.")
    people = (await session.execute(select(_contacts).where(_contacts.c.company_id == account_id).order_by(_contacts.c.created_at))).all()
    sequences: dict[uuid.UUID, list[Any]] = {}
    if people:
        rows = await session.execute(select(_sequences).where(_sequences.c.contact_id.in_([p.id for p in people])))
        for seq in rows.all():
            sequences.setdefault(seq.contact_id, []).append(seq)

    to_draft: list[DraftCandidate] = []
    ready = launched = stopped = 0
    for person in people:
        drafts = sequences.get(person.id, [])
        sent = any(s.instantly_campaign_id or s.launched_at or (s.status or "").lower() in _SENT for s in drafts)
        if sent:
            launched += 1
        elif stop_reason(person):
            stopped += 1
        elif drafts:
            ready += 1 if person.email else 0
        else:
            name = f"{person.first_name or ''} {person.last_name or ''}".strip() or person.email or "Unnamed"
            to_draft.append(DraftCandidate(id=person.id, name=name, title=person.title, persona=person.persona, has_email=bool(person.email)))
    # Reachable people in a known buying role first: the ones worth an AI draft.
    to_draft.sort(key=lambda person: (not person.has_email, person.persona in (None, "", "unknown")))
    return AccountAiOutreach(to_draft=to_draft, ready=ready, launched=launched, stopped=stopped)
