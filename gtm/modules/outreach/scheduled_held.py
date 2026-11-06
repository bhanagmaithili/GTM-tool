"""Telling a rep when an email they scheduled for later has been held (F2-b). Safety first: a held email is already not sent, so this only makes sure the rep knows, and why.

A scheduled email is held, never sent, when the prospect replies, opts out, is marked do not contact or not interested, or the campaign stops before its time.
That already happens where it always did (the reply handling, the campaign ending, the send-time checks); this looks for those emails each minute and raises one task for the rep, once per scheduled time.
Nothing here sends, changes or discards anything, and an error in it is logged and never stops the tick.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import fit_hold, system_tasks
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.vocabulary import REPLY_HOLD
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT

log = logging.getLogger(__name__)
ACTION = "scheduled_held"
LOOK_BACK = timedelta(days=2)
_SCHEDULED = ("approved", "scheduled", "held", "discarded")
_TASKS_TABLE = system_tasks.tasks
_d = OutreachDraftRecord


def reason_for(draft: OutreachDraftRecord, contact: ProspectRecord | None, enrollment: EnrollmentRecord | None) -> str | None:
    """Why this scheduled email won't go, in plain words, or None if nothing's stopping it."""
    if contact is not None and contact.do_not_contact:
        return "they are marked do not contact" + (f" ({contact.do_not_contact_reason})" if contact.do_not_contact_reason else "")
    if contact is not None and contact.sequence_status == "not_interested":
        return "they were marked not interested"
    if draft.status == "held" and draft.hold_reason == REPLY_HOLD or (contact is not None and contact.sequence_status == "replied") or (enrollment is not None and enrollment.replied_at is not None):
        return "they replied"
    if draft.status == "held":
        return fit_hold.current(draft.hold_reason) or "it was held"
    if draft.status == "discarded" or (enrollment is not None and enrollment.status not in OPEN_ENROLLMENT):
        return "its campaign was stopped" + (f" ({enrollment.stop_reason})" if enrollment is not None and enrollment.stop_reason else "")
    return None


async def sweep(session: AsyncSession, now: datetime) -> int:
    """One task for the rep per held scheduled email. Never raises."""
    try:
        async with session.begin_nested():
            return await _sweep(session, now)
    except Exception:  # noqa: BLE001 - telling the rep is an extra, never a reason the tick stops
        log.exception("scheduled email notices failed")
        return 0


async def _sweep(session: AsyncSession, now: datetime) -> int:
    rows = (await session.execute(
        select(_d, ProspectRecord, EnrollmentRecord).join(ProspectRecord, ProspectRecord.id == _d.contact_id).join(EnrollmentRecord, EnrollmentRecord.id == _d.enrollment_id)
        .where(_d.send_after.is_not(None), _d.sent_at.is_(None), _d.status.in_(_SCHEDULED), _d.send_after > now - LOOK_BACK).limit(500)
    )).all()  # fmt: skip
    told = 0
    for draft, contact, enrollment in rows:
        why = reason_for(draft, contact, enrollment)
        key = f"scheduled_held:{draft.id}:{draft.send_after.isoformat()}"
        if why is None or await session.scalar(select(_TASKS_TABLE.c.id).where(_TASKS_TABLE.c.system_key == key).limit(1)):
            continue
        await system_tasks.add(
            session, action=ACTION, title=f"Your scheduled email to {contact.name} was held", description=f"It was set to go out later, but {why}, so it did not go. Nothing was sent. Open Review & send to see it and decide what to do.",
            entity_type="contact", entity_id=contact.id, assigned_to=enrollment.sender_id, payload={"draft_id": str(draft.id), "reason": why, "send_after": draft.send_after.isoformat()}, system_key=key, now=now, enrollment_id=enrollment.id,
        )  # fmt: skip
        told += 1
    return told
