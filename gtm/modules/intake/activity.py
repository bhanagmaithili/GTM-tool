"""A lead's history: what happened to it, in order (R21 release 2, 14 Nov 2026).

Everything that changes a lead writes a line here in the same transaction: it arrived, an agent qualified it, someone was assigned (and how the
territory was found), research started, a person decided. Nothing is edited or deleted; a lead's history is kept as long as the lead is.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake.models import LeadActivityRecord as Event
from gtm.modules.intake.schemas import LeadEvent
from gtm.platform.identity import UserRecord

log = logging.getLogger(__name__)
KINDS = (
    "arrived", "qualification_run", "fit", "not_a_fit", "assigned", "research_started", "annie_approved", "annie_overturned", "annie_ignored",
    "converted", "accepted_by_hand", "rejected", "duplicate", "reopened", "qualification_sent", "location_sent", "location_found", "location_none", "chat_posted",
    "prospect_added", "sequence_started", "sequence_held", "side_set", "late_alert",
    "event_captured", "event_touch", "event_debrief", "not_a_fit_confirmed",
)  # fmt: skip


def _clip(text: str, limit: int = 4000) -> str:
    """A line of history is kept whole; one longer than the limit ends at a word boundary with an ellipsis, never mid-word."""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"


def add(session: AsyncSession, lead_id: uuid.UUID, kind: str, summary: str, *, actor_id: uuid.UUID | None = None, agent: str | None = None, detail: dict[str, Any] | None = None, at: datetime | None = None) -> Event:
    """One line of history. The caller commits with whatever else it changed."""
    row = Event(id=uuid.uuid4(), lead_id=lead_id, at=at or datetime.now(UTC), kind=kind, summary=_clip(summary), actor_id=actor_id, agent=agent, detail=detail or {})
    session.add(row)
    return row


async def history(session: AsyncSession, lead_id: uuid.UUID) -> list[LeadEvent]:
    rows = (await session.scalars(select(Event).where(Event.lead_id == lead_id).order_by(Event.at, Event.id))).all()
    names = {row.id: row.name for row in await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({r.actor_id for r in rows if r.actor_id})))} if any(r.actor_id for r in rows) else {}
    return [LeadEvent(id=r.id, at=r.at, kind=r.kind, summary=r.summary, by=names.get(r.actor_id) if r.actor_id else None, agent=r.agent, detail=r.detail or {}) for r in rows]


async def record(session: AsyncSession, lead_id: uuid.UUID, kind: str, summary: str | Callable[[], str], **fields: Any) -> bool:
    """``add`` inside a savepoint: a history line that can't be written is logged and skipped, and never costs a lead or a decision (CRM Agent's rule: never lose a lead)."""
    try:
        async with session.begin_nested():
            add(session, lead_id, kind, summary() if callable(summary) else summary, **fields)  # the wording is built inside the guard too
            await session.flush()
        return True
    except Exception:  # noqa: BLE001
        log.exception("lead %s: the history line %r was not written", lead_id, kind)
        return False
