"""Which identities a card can go from (spec 49.6), each with what it has left today. Only for an email whose From isn't settled yet."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import inbox_limits as limits
from gtm.modules.outreach.alias_schemas import FromChoice
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.vocabulary import EMAIL_CHANNELS, INBOX_ACTIVE, NOT_IN_USE, REPLY_EMAIL
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.vocabulary import outreach_settings

_i = OutreachInboxRecord
OPEN = ("draft", "approved", "scheduled")


def fixed(draft: OutreachDraftRecord, heard_from: uuid.UUID | None) -> bool:
    """Whether its From is settled already: it's gone, it's being sent, it answers a thread, or they've heard from someone already."""
    return draft.channel not in EMAIL_CHANNELS or draft.status not in OPEN or draft.claimed_at is not None or draft.channel == REPLY_EMAIL or draft.thread == "reply" or heard_from is not None


async def choices(session: AsyncSession, drafts: list[tuple[OutreachDraftRecord, EnrollmentRecord]], heard: dict[tuple[uuid.UUID, uuid.UUID], uuid.UUID], now: datetime) -> dict[uuid.UUID, list[FromChoice]]:
    """The drop-down for each card that has one: the sender's identities that can send, each with what's left today."""
    open_ones = [(draft, enrollment) for draft, enrollment in drafts if not fixed(draft, heard.get((draft.contact_id, enrollment.sender_id)))]
    if not open_ones:
        return {}
    senders = {enrollment.sender_id for _, enrollment in open_ones}
    rows = (await session.scalars(select(_i).where(_i.user_id.in_(senders), _i.status.not_in(NOT_IN_USE)).order_by(_i.email))).all()
    conf = await engine.settings(session)
    outreach, today = outreach_settings(conf), await limits.days_for(session, conf, now, senders)
    able: dict[uuid.UUID, list[FromChoice]] = {}
    for inbox in rows:
        if inbox.status == INBOX_ACTIVE and limits.cap_today(inbox, outreach, now) > 0:
            left = max(limits.room_with_mailbox(inbox, [other for other in rows if other.user_id == inbox.user_id], outreach, now, today), 0)
            able.setdefault(inbox.user_id, []).append(FromChoice(inbox_id=inbox.id, email=inbox.send_as_address or inbox.email, kind="alias" if limits.is_alias(inbox) else "mailbox", left_today=left))
    return {draft.id: able[enrollment.sender_id] for draft, enrollment in open_ones if len(able.get(enrollment.sender_id, [])) > 1}
