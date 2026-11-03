"""One draft written on demand, at any hour, to see the drafter work (Settings → Integrations → Agent Studio).

It starts the default campaign for one contact, without waiting for an inbox with room, as Monday's drafts don't. Nothing here sends: a draft goes only once someone approves it.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import capacity, drafter, page
from gtm.modules.outreach import settings as outreach_settings_module
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.schemas import DraftCard
from gtm.modules.outreach.vocabulary import WRITTEN_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, rules
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable

_d = OutreachDraftRecord


async def draft_now(session: AsyncSession, actor: Actor, email: str, now: datetime) -> DraftCard:
    """It lands on this admin's own Review & send, so a test doesn't turn up in a rep's list."""
    if not actor.is_admin or actor.impersonated_by:
        raise Forbidden("Only an admin can do this.")
    contact = await session.scalar(select(ProspectRecord).where(func.lower(ProspectRecord.email) == email.strip().lower()).limit(1))
    if contact is None:
        raise NotFound("Nobody in the CRM has that email address.")
    conf = await engine.settings(session)
    [check] = await rules.checks(session, actor_id=actor.user_id, is_admin=True, prospect_ids=[contact.id], emails=False, settings=conf, send_as="me", reviewed=True)
    if not check.ok:
        raise Unprocessable(check.reason or "They can't join a campaign right now.")
    sequence = await outreach_settings_module.default_sequence(session, actor)
    if sequence.current_version_id is None:
        raise Conflict("The default campaign isn't live yet. Publish it in Settings → Outreach.")
    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    enrollment = EnrollmentRecord(
        id=uuid.uuid4(), contact_id=contact.id, sequence_id=sequence.id, workspace=sequence.workspace, version_id=sequence.current_version_id, enrolled_by=actor.user_id, sender_id=actor.user_id, enrolled_at=now, current_step=0, status="active", timezone=capacity.timezone_for(contact, account),
    )  # fmt: skip
    try:
        async with session.begin_nested():
            session.add(enrollment)
            await session.flush()
            await engine.schedule_next(session, enrollment, after=0, base=now, conf=conf)
            await session.flush()
    except IntegrityError:
        raise Unprocessable("They've just joined a campaign.") from None
    draft = await session.scalar(select(_d).where(_d.enrollment_id == enrollment.id, _d.channel.in_(WRITTEN_CHANNELS), _d.status == "draft").order_by(_d.created_at).limit(1))
    if draft is None:
        raise Unprocessable("The default campaign has nothing for the agent to write for them first.")
    # So it shows under Due today, whatever the hour. The sending window only matters once it's approved.
    run = await session.get(RunRecord, draft.run_id) if draft.run_id else None
    if run is not None:
        run.due_at = now
    await drafter.queue_one(session, draft, actor.user_id, None, actor.user_id, now)
    await session.flush()
    card = await page.card_of(session, draft.id)
    await session.commit()
    return card
