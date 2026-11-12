"""A LinkedIn step that went: logged like any touch, and the campaign moves on. The same whether a rep sent it by hand or Watchtower did."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import String, Text, column, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import system_tasks
from gtm.modules.outreach.models import ContactLinkedInLinkRecord, OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import RunRecord

_activities = table(
    "activities", column("id", UUID(as_uuid=True)), column("type", String), column("medium", String), column("source", String), column("content", Text), column("created_at"), column("created_by_id", UUID(as_uuid=True)), column("contact_id", UUID(as_uuid=True)), column("metadata", JSONB),
)  # fmt: skip
_l = ContactLinkedInLinkRecord
_RANK = {"none": 0, "unknown": 0, "pending": 1, "connected": 2, "messaged": 3, "replied": 4}


async def set_link(session: AsyncSession, contact_id: uuid.UUID, user_id: uuid.UUID, status: str, now: datetime, *, source: str = "watchtower") -> None:
    """Where this rep stands with this person. It only moves forward, bar a withdrawn request."""
    row = await session.scalar(select(_l).where(_l.contact_id == contact_id, _l.user_id == user_id))
    if row is None:
        row = _l(id=uuid.uuid4(), contact_id=contact_id, user_id=user_id, status="none", source=source, updated_at=now)
        session.add(row)
    if _RANK.get(status, 0) >= _RANK.get(row.status, 0) or status == "none":
        row.status, row.source = status, source
    if status == "connected" and row.connected_at is None:
        row.connected_at = now
    if status in ("messaged", "replied"):
        row.last_message_at = now
    row.updated_at = now
    await session.flush()


async def log(session: AsyncSession, contact_id: uuid.UUID, by: uuid.UUID | None, content: str | None, metadata: dict, now: datetime) -> uuid.UUID:
    activity_id = uuid.uuid4()
    await session.execute(_activities.insert().values(id=activity_id, type="linkedin", medium="linkedin", source="campaign", content=content, created_at=now, created_by_id=by, contact_id=contact_id, metadata=metadata))
    return activity_id


async def record_sent(session: AsyncSession, draft: OutreachDraftRecord, by: uuid.UUID | None, now: datetime, *, via: str | None = None, content: str | None = None, extra: dict | None = None, counted_as: uuid.UUID | None = None, count: bool = True) -> None:
    """``content``: what's logged in place of the drafted words, when those may not be what went. ``extra``: more for the activity's metadata. ``count=False``: done, but no activity is logged (a connection the rep never asked for). ``counted_as``: the activity that already counts
    this touch (a read made one before the step could be matched): the step is done from it and nothing is logged twice."""
    draft.status, draft.sent_at, draft.updated_at = "sent", now, now
    draft.send_note = None
    contact = await session.get(ProspectRecord, draft.contact_id)
    activity_id = counted_as or (await log(session, draft.contact_id, by, content or draft.body, {"event": draft.channel, "step_index": draft.step_index, "draft_id": str(draft.id), **({"via": via} if via else {}), **(extra or {})}, now) if count else None)
    if contact is not None:
        contact.linkedin_last_at = now
        if draft.channel == "linkedin_connect" and (contact.linkedin_status or "none") == "none":
            contact.linkedin_status = "sent"
    if by is not None:
        await set_link(session, draft.contact_id, by, "pending" if draft.channel == "linkedin_connect" else "messaged", now, source=via or "manual_log")
    if draft.signal_id:
        await system_tasks.close(session, now=now, status="completed", system_key=f"signal_touch:{draft.id}")
    run = await session.get(RunRecord, draft.run_id) if draft.run_id else None
    if run is not None:
        run.activity_id = activity_id
        # Sent from Review & send, so the manual task beside the campaign is done too.
        if run.task_id:
            await engine.complete_task(session, run.task_id)
        await engine.advance(session, run, status="done", outcome="sent", at=now)
