"""A WhatsApp, iMessage or video pitch step in a campaign (Rakesh, 14 Nov 2026): the rep sends it themselves, from their own phone or app.

Review & send shows one card for it when it's due, with the step's message (merge fields filled) to copy, and Mark sent. Nothing is sent by the
CRM and nothing is checked: Mark sent is the rep's word. It is logged once, as an activity of its own type on the day it's marked, credited to
the rep and flagged as marked by hand, and the campaign moves to its next step, exactly as when a call step is logged.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import String, Text, column, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import delivery, fit_hold
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.vocabulary import CHANNEL_LABELS, HAND_CHANNELS
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import RunRecord
from gtm.platform.errors import Unprocessable

_activities = table(
    "activities", column("id", UUID(as_uuid=True)), column("type", String), column("medium", String), column("source", String), column("content", Text), column("created_at"), column("created_by_id", UUID(as_uuid=True)), column("contact_id", UUID(as_uuid=True)), column("metadata", JSONB),
)  # fmt: skip


async def mark_sent(session: AsyncSession, draft: OutreachDraftRecord, by: uuid.UUID, now: datetime) -> uuid.UUID:
    """The rep says it went. One activity, the draft closed as sent, and the campaign moves on. The caller commits."""
    if draft.channel not in HAND_CHANNELS:
        raise Unprocessable("Only a step you send yourself is marked sent here.")
    if draft.status != "draft":
        raise Unprocessable("It isn't waiting to be sent.")
    if held := await fit_hold.note_of(session, draft.enrollment_id):
        raise Unprocessable(held)  # Not a fit or rejected: nothing goes to them, so it can't be marked sent either.
    activity_id = uuid.uuid4()
    label = CHANNEL_LABELS[draft.channel]
    await session.execute(_activities.insert().values(
        id=activity_id, type=draft.channel, medium=draft.channel, source="campaign", content=f"{label}: {draft.body}" if draft.body else f"{label} sent", created_at=now, created_by_id=by, contact_id=draft.contact_id,
        metadata={"event": draft.channel, "step_index": draft.step_index, "draft_id": str(draft.id), "marked_by_hand": True, "logged_via": "review_and_send"},
    ))  # fmt: skip
    draft.status, draft.sent_at, draft.approved_by, draft.approved_at = "sent", now, by, now
    delivery.mark(draft, delivery.DONE_BY_HAND, None, None, now)
    run = await session.get(RunRecord, draft.run_id) if draft.run_id else None
    if run is not None:
        run.activity_id = activity_id
        if run.task_id:
            await engine.complete_task(session, run.task_id)
        await engine.advance(session, run, status="done", outcome="sent", at=now)
    return activity_id
