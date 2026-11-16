"""The voice record, and the compact form the drafting agents receive."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.author_voice.models import AuthorVoiceRecord as Record
from gtm.modules.author_voice.schemas import AuthorVoice, AuthorVoiceChange
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden

MAX_SAMPLES, MAX_TOPICS = 5, 20


def may_edit(actor: Actor, user_id: uuid.UUID) -> bool:
    """The person themselves, or an admin."""
    return actor.is_admin or actor.user_id == user_id


def require_marketing(actor: Actor) -> None:
    if not actor.can("marketing_workspace"):
        raise Forbidden("Author voices are for the Marketing team.")


def view(user_id: uuid.UUID, row: Record | None) -> AuthorVoice:
    if row is None:
        return AuthorVoice(user_id=user_id, topics=[], samples=[], notes="", updated_at=None)
    return AuthorVoice(user_id=user_id, topics=list(row.topics or []), samples=list(row.samples or []), notes=row.notes or "", updated_at=row.updated_at)  # type: ignore[arg-type]


async def save(session: AsyncSession, actor: Actor, user_id: uuid.UUID, body: AuthorVoiceChange, now: datetime) -> Record:
    if not may_edit(actor, user_id):
        raise Forbidden("Only the person themselves or an admin can change a voice.")
    row = await get_row(session, user_id)
    topics = [t.strip() for t in body.topics if t.strip()][:MAX_TOPICS]
    samples = [s.model_dump() for s in body.samples if s.text.strip()][:MAX_SAMPLES]
    if row is None:
        row = Record(user_id=user_id)
        session.add(row)
    row.topics, row.samples, row.notes, row.updated_by_id, row.updated_at = topics, samples, body.notes.strip(), actor.user_id, now
    return row


async def get_row(session: AsyncSession, user_id: uuid.UUID) -> Record | None:
    return await session.scalar(select(Record).where(Record.user_id == user_id))


async def for_agent(session: AsyncSession, user_id: uuid.UUID | None) -> dict[str, Any] | None:
    """The additive ``author_voice`` payload key: {user_id, topics, samples[{title,text,url}], notes}, or None when the person has no voice recorded. Samples are their own writing, sent as text only."""
    row = await get_row(session, user_id) if user_id else None
    if row is None or not (row.topics or row.samples or row.notes):
        return None
    return {"user_id": str(user_id), "topics": list(row.topics or []), "samples": list(row.samples or []), "notes": row.notes or ""}
