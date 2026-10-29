"""A rep's own prep notes for a call or a meeting: whatever they gathered elsewhere (their own AI, their own digging, a
colleague) pasted in, and kept beside our prep with who added them and when. They're the rep's words: nothing checks or
sources them, and they cost us nothing. Each save is a row, so earlier notes stay on record; removing them hides them.

``pasteable`` turns what our prep would have read into text a rep can take to their own AI: the citation keys our
brief needs are noise there.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.research.models import ResearchBrief
from gtm.modules.research.schemas import PrepNotes
from gtm.platform.auth import Actor
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

# Notes live beside the AI runs under their own kinds, so a prep's reads never take a pasted note for a brief.
KINDS = {"call": "call_notes", "meeting": "meeting_notes"}

_KEYS = re.compile(r"\s*\[(?:crm|knowledge):[^\]]*\]")
_CITING = re.compile(r";\s*cite these sources by the keys in brackets|\s*\(cite by the keys? in brackets\)")


def pasteable(text: str) -> str:
    """Our prep's context without the citation keys and the instructions about them."""
    return _CITING.sub("", _KEYS.sub("", text)).strip()


def _where(prep: str, subject: dict[str, uuid.UUID]) -> list:
    return [ResearchBrief.kind == KINDS[prep], ResearchBrief.status == "ready", *(getattr(ResearchBrief, k) == v for k, v in subject.items())]


async def latest(session: AsyncSession, prep: str, **subject: uuid.UUID) -> PrepNotes | None:
    # By when they were saved: two pastes in one transaction share its created_at.
    order = (ResearchBrief.finished_at.desc().nulls_last(), ResearchBrief.created_at.desc())
    row = await session.scalar(select(ResearchBrief).where(*_where(prep, subject)).order_by(*order).limit(1))
    text = str((row.content or {}).get("text") or "").strip() if row else ""
    if not row or not text:
        return None
    user = await session.get(UserRecord, row.requested_by_id) if row.requested_by_id else None
    return PrepNotes(text=text, by=PersonRef(id=user.id, name=user.name) if user else None, at=row.finished_at or row.created_at)


async def save(session: AsyncSession, prep: str, actor: Actor, text: str, **subject: uuid.UUID) -> None:
    session.add(ResearchBrief(kind=KINDS[prep], status="ready", requested_by_id=actor.user_id, content={"text": text.strip()}, sources=[],
                              finished_at=datetime.now(timezone.utc), **subject))  # fmt: skip
    await session.commit()


async def remove(session: AsyncSession, prep: str, **subject: uuid.UUID) -> None:
    await session.execute(update(ResearchBrief).where(*_where(prep, subject)).values(status="removed"))
    await session.commit()
