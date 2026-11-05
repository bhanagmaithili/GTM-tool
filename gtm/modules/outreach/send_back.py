"""Send all back to review (Rakesh, 5 Nov): see ``send_back_to_review``."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import queue as linkedin_queue, verify
from gtm.modules.linkedin_send.models import LinkedInSendItemRecord
from gtm.modules.outreach import delivery, fit_hold
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.schemas import SendBackResult
from gtm.modules.outreach.vocabulary import LINKEDIN_CHANNELS
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform.auth import Actor

_d = OutreachDraftRecord


async def send_back_to_review(session: AsyncSession, actor: Actor, now: datetime) -> SendBackResult:
    """Every LinkedIn step of the signed-in rep's that is waiting for Watchtower goes back to a draft on Review & send, words kept (Rakesh, 5 Nov):
    approved or scheduled with an item on the send queue, or marked sent and being checked. The queue item and any open check are closed, so an old
    check can't confirm it later. Nothing is sent or logged. Undo is approving again. A step Watchtower has right now, or one held, is left alone."""
    rows = (await session.scalars(
        select(_d).join(EnrollmentRecord, EnrollmentRecord.id == _d.enrollment_id)
        .where(EnrollmentRecord.sender_id == actor.user_id, _d.channel.in_(LINKEDIN_CHANNELS), _d.status.in_(("approved", "scheduled", verify.CHECKING)))
        .order_by(_d.created_at).with_for_update(of=_d)
    )).all()  # fmt: skip
    queued = {item.draft_id for item in (await session.scalars(select(LinkedInSendItemRecord).where(LinkedInSendItemRecord.rep_user_id == actor.user_id, LinkedInSendItemRecord.status.in_(("approved", "picked"))))).all()}
    held = await fit_hold.notes_for(session, {draft.enrollment_id for draft in rows})
    returned = skipped = 0
    for draft in rows:
        if draft.status != verify.CHECKING and draft.id not in queued:
            continue  # approved to go some other way: not waiting for Watchtower
        if draft.enrollment_id in held or await linkedin_queue.taken_now(session, draft.id, now):
            skipped += 1
            continue
        await linkedin_queue.cancel_for_draft(session, draft.id, now)
        for check in (await session.scalars(select(verify.VerifyCheckRecord).where(verify.VerifyCheckRecord.draft_id == draft.id, verify.VerifyCheckRecord.status == verify.CHECKING))).all():
            check.status, check.resolved_at = "returned", now
        draft.status, draft.approved_by, draft.approved_at, draft.scheduled_for = "draft", None, None, None
        draft.send_note, draft.linkedin_clicked_at, draft.updated_at = None, None, now
        delivery.clear(draft, now)
        returned += 1
    await session.commit()
    return SendBackResult(returned=returned, skipped=skipped)
