"""A strong signal on someone in a campaign (spec 21.5 and 21.8): the draft waiting for them is rewritten around it, and if nothing's waiting a rep gets a signal touch to approve.

Both would tell one person the same news twice, so it's one or the other.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.outreach import settings as outreach_settings_module
from gtm.modules.outreach import system_tasks
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.vocabulary import SIGNAL_ACTION
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import rules
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord

_d = OutreachDraftRecord
_e = EnrollmentRecord
_p = ProspectRecord
_s = IntentSignalRecord
CURSOR = "signals_seen_at"


async def _enrolled(session: AsyncSession, signal: IntentSignalRecord) -> list[tuple[EnrollmentRecord, ProspectRecord]]:
    who = _p.id == signal.contact_id if signal.contact_id else _p.company_id == signal.company_id
    rows = await session.execute(
        select(_e, _p).join(_p, _p.id == _e.contact_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id).where(_e.status == "active", SequenceRecord.reviewed.is_(True), who).order_by(_p.rank.asc().nulls_last(), _p.id)
    )
    return [(enrollment, contact) for enrollment, contact in rows.all()]


async def _touch(session: AsyncSession, enrollment: EnrollmentRecord, contact: ProspectRecord, signal: IntentSignalRecord, now: datetime) -> None:
    channel = "email" if rules.can_be_emailed(contact) else "linkedin_message" if contact.linkedin_url else None
    if channel is None:
        return
    if await session.scalar(select(_d.id).where(_d.enrollment_id == enrollment.id, _d.signal_id == signal.id).limit(1)):
        return
    draft = _d(
        id=uuid.uuid4(), enrollment_id=enrollment.id, workspace=enrollment.workspace, contact_id=contact.id, account_company_id=contact.company_id, channel=channel, thread="reply" if channel == "email" and enrollment.gmail_thread_id else "new" if channel == "email" else None, status="draft",
        signal_id=signal.id, edited=False, needs_refresh=False, updated_with_signal=False, created_at=now, updated_at=now,
    )  # fmt: skip
    session.add(draft)
    await session.flush()
    await system_tasks.add(
        session, action=SIGNAL_ACTION, title=f"Add a signal touch: {contact.name}", description=(signal.detail or signal.type or "A strong signal.")[:500], entity_type="contact", entity_id=contact.id, assigned_to=enrollment.sender_id or enrollment.enrolled_by,
        payload={"draft_id": str(draft.id), "signal_id": str(signal.id)}, system_key=f"signal_touch:{draft.id}", now=now, enrollment_id=enrollment.id,
    )  # fmt: skip


async def scan(session: AsyncSession, now: datetime) -> int:
    """Signals since the last look. The first look starts from now, so old news doesn't set off a flood."""
    state = await outreach_settings_module.state_of(session)
    seen = state.get(CURSOR)
    if not seen:
        await outreach_settings_module.save_state(session, {CURSOR: now.isoformat()})
        await session.commit()
        return 0
    since = datetime.fromisoformat(seen)
    found = (await session.scalars(select(_s).where(_s.created_at > since, _s.created_at <= now, _s.strength == "strong", _s.polarity == "positive", (_s.contact_id.is_not(None)) | (_s.company_id.is_not(None))).order_by(_s.created_at))).all()
    handled = 0
    for signal in found:
        enrolled = await _enrolled(session, signal)
        if not enrolled:
            continue
        waiting = (await session.scalars(select(_d).where(_d.enrollment_id.in_([enrollment.id for enrollment, _ in enrolled]), _d.status == "draft", _d.body.is_not(None), _d.edited.is_(False), _d.run_id.is_not(None)))).all()
        for draft in waiting:
            draft.needs_refresh, draft.updated_at = True, now
        if not waiting:
            await _touch(session, *enrolled[0], signal, now)
        handled += 1
    await outreach_settings_module.save_state(session, {CURSOR: now.isoformat()})
    await session.commit()
    return handled
