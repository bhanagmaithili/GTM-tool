"""Research runs as rows: start one (or get the one under way), finish it with its brief, or fail it with why."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.research.models import ResearchBrief

# A run still "running" after this long died with its process; a new one may start.
STALE = timedelta(minutes=15)
_SUBJECT = ("account_id", "prospect_id", "meeting_id")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _for(kind: str, subject: dict[str, uuid.UUID | None]):
    where = [ResearchBrief.kind == kind]
    for name in _SUBJECT:
        value = subject.get(name)
        if value is not None:
            where.append(getattr(ResearchBrief, name) == value)
    return where


async def latest(session: AsyncSession, kind: str, *, ready: bool = False, **subject: uuid.UUID | None) -> ResearchBrief | None:
    """The newest run for this subject (only finished ones with ``ready``)."""
    where = _for(kind, subject)
    if ready:
        where.append(ResearchBrief.status == "ready")
    return await session.scalar(select(ResearchBrief).where(*where).order_by(ResearchBrief.created_at.desc()).limit(1))


def running(brief: ResearchBrief | None) -> bool:
    return bool(brief and brief.status == "running" and brief.created_at and _now() - brief.created_at < STALE)


async def start(session: AsyncSession, kind: str, requested_by: uuid.UUID | None, **subject: uuid.UUID | None) -> tuple[ResearchBrief, bool]:
    """A new run, or the one already under way for this subject (``False``): one click never pays twice."""
    current = await latest(session, kind, **subject)
    if running(current):
        return current, False  # type: ignore[return-value]
    brief = ResearchBrief(kind=kind, status="running", requested_by_id=requested_by, sources=[], **{k: v for k, v in subject.items() if k in _SUBJECT})
    session.add(brief)
    await session.commit()
    await session.refresh(brief)
    return brief, True


async def finish(session: AsyncSession, brief_id: uuid.UUID, *, content: dict[str, Any], sources: list[dict[str, Any]], model: str,
                 searches: int, cost: Decimal) -> None:  # fmt: skip
    brief = await session.get(ResearchBrief, brief_id)
    if brief is None:
        return
    brief.status, brief.content, brief.sources = "ready", content, sources
    brief.model, brief.searches, brief.cost_usd, brief.finished_at = model, searches, cost, _now()
    await session.commit()


async def fail(session: AsyncSession, brief_id: uuid.UUID, error: str, *, model: str | None = None, searches: int = 0,
               cost: Decimal = Decimal(0)) -> None:  # fmt: skip
    brief = await session.get(ResearchBrief, brief_id)
    if brief is None:
        return
    brief.status, brief.error, brief.finished_at = "failed", error[:1000], _now()
    brief.model, brief.searches, brief.cost_usd = model, searches, cost
    await session.commit()
