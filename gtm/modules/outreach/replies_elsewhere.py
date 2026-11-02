"""A reply beyond the alias inbox's own path: one a rep's main mailbox read first or only, which the agent still reads because that's what honours an opt-out (spec 24.2), and the bell that tells a rep any reply has come."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.alerts.replies import reply_alerts
from gtm.modules.dealcycle.tell import _bell
from gtm.modules.outreach import replies, touches
from gtm.modules.outreach.vocabulary import REPLY_SLOT
from gtm.modules.prospect_runs import queueing
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord


async def tell_the_rep(session: AsyncSession, contact_id: uuid.UUID, sender_id: uuid.UUID | None, *, message_id: str | None, subject: str | None, text: str | None, now: datetime) -> int:
    """A campaign reply lands in an outreach inbox nobody watches, so the "A prospect replied" rule tells its owner, and whoever sends the campaign. Once per reply."""
    if not message_id:
        return 0
    alerts = await reply_alerts(session, contact_id=contact_id, received_by=None, key=message_id, subject=subject, text=text)
    if not alerts:
        return 0
    told = {alert.user_id for alert in alerts}
    first = alerts[0]
    rows = [(alert.user_id, alert) for alert in alerts] + ([(sender_id, first)] if sender_id and sender_id not in told else [])
    count = 0
    for user_id, alert in rows:
        if await session.scalar(select(_bell.c.id).where(_bell.c.user_id == user_id, _bell.c.dedup_key == alert.dedup_key).limit(1)):
            continue
        await session.execute(_bell.insert().values(id=uuid.uuid4(), user_id=user_id, type=alert.kind, title=alert.title[:300], body=alert.body, action_payload=alert.payload, dedup_key=alert.dedup_key, created_at=now, updated_at=now))
        count += 1
    return count


async def unread(session: AsyncSession, contact_id: uuid.UUID, message_id: str | None) -> uuid.UUID | None:
    """This person's logged message, if no agent has been asked to read it yet."""
    if not message_id:
        return None
    a = touches.activities.c
    found = await session.scalar(select(a.id).where(a.email_message_id == message_id, a.contact_id == contact_id).limit(1))
    if found is None:
        return None
    asked = await session.scalar(select(StudioRunRecord.id).where(StudioRunRecord.job_slot == REPLY_SLOT, StudioRunRecord.request["activity_id"].astext == str(found)).limit(1))
    return None if asked else found


async def read_from_mailbox(session: AsyncSession, contact_id: uuid.UUID, *, message_id: str | None, subject: str | None, sender: str | None, now: datetime) -> bool:
    """Someone we've run a campaign to wrote to a rep's own mailbox. Their campaign has ended there and the rep has been told, so the run only acts on an opt-out."""
    slot = await session.get(StudioJobSlotRecord, REPLY_SLOT)
    if not queueing.automatic_allowed() or slot is None or not slot.ready:
        return False
    activity_id = await unread(session, contact_id, message_id)
    enrollment_id = await replies._enrollment_for(session, contact_id, None)
    contact = await session.get(ProspectRecord, contact_id)
    if activity_id is None or enrollment_id is None or contact is None or contact.do_not_contact:
        return False
    session.add(StudioRunRecord(
        id=uuid.uuid4(), job_slot=REPLY_SLOT, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=None, queued_at=now, counts={}, skipped=[],
        request={
            "from_mailbox": True, "contact_id": str(contact_id), "company_id": str(contact.company_id) if contact.company_id else None, "enrollment_id": str(enrollment_id), "activity_id": str(activity_id),
            "inbox_id": None, "thread_id": None, "rfc": message_id, "subject": subject, "from": sender, "received_at": now.isoformat(),
        },
    ))  # fmt: skip
    await session.flush()
    return True
