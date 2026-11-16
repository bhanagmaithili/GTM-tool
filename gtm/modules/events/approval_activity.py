"""A request's one history: its own lines (``event_approval_activity``) merged with the answers and comments phase 1 kept in ``event_approval_decisions``.

Append-only: nothing here edits or deletes a line. Old requests have no "ask" line, so the page shows one made from the request itself.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import vocabulary as v
from gtm.modules.events.approval_reply_text import DECISION_HINT, looks_like_decision
from gtm.modules.events.approval_schemas import HistoryItem
from gtm.modules.events.models import EventApprovalActivityRecord, EventApprovalDecisionRecord, EventApprovalRecord
from gtm.platform.schemas import PersonRef


def _hint(line: EventApprovalActivityRecord) -> str | None:
    """An emailed reply that starts like an answer says plainly that it is not one."""
    return DECISION_HINT if line.kind == "email_reply" and looks_like_decision(line.text or "") else None


async def record(session: AsyncSession, row: EventApprovalRecord, kind: str, text: str | None, by_id: uuid.UUID | None, now: datetime, ref: dict[str, Any] | None = None) -> EventApprovalActivityRecord:
    """Add one line. The caller commits."""
    assert kind in v.ACTIVITY_KINDS, kind
    line = EventApprovalActivityRecord(id=uuid.uuid4(), approval_id=row.id, event_id=row.event_id, kind=kind, text=text, ref=ref, by_id=by_id, at=now, workspace=row.workspace)
    session.add(line)
    await session.flush()
    return line


async def history(session: AsyncSession, row: EventApprovalRecord, names: dict[uuid.UUID, str]) -> list[HistoryItem]:
    """Answers, comments and activity lines in one list, oldest first (ties keep the ask first, the rest in the order they were written)."""
    lines = list((await session.scalars(select(EventApprovalActivityRecord).where(EventApprovalActivityRecord.approval_id == row.id))).all())
    answers = list((await session.scalars(select(EventApprovalDecisionRecord).where(EventApprovalDecisionRecord.approval_id == row.id))).all())

    def person(user_id: uuid.UUID | None) -> PersonRef | None:
        return PersonRef(id=user_id, name=names.get(user_id, "Someone")) if user_id else None

    # A "reset" line (the amount or currency changed after a yes) is shown as a change line; the answers it set aside stay in the list below.
    items = [HistoryItem(id=a.id, kind="change" if a.kind == "reset" else a.kind, text=a.text, by=person(a.by_id), at=a.at, hint=_hint(a)) for a in lines]  # type: ignore[arg-type]
    if not any(i.kind == "ask" for i in items):
        items.append(HistoryItem(id=row.id, kind="ask", text=row.description, by=person(row.requested_by_id), at=row.created_at))
    for d in answers:
        is_comment = d.decision == v.COMMENT
        items.append(HistoryItem(id=d.id, kind="comment" if is_comment else "decision", text=d.reason, decision=None if is_comment else d.decision, by=person(d.decided_by_id), at=d.decided_at))
    items.sort(key=lambda i: (i.at, 0 if i.kind == "ask" else 1))
    return items
