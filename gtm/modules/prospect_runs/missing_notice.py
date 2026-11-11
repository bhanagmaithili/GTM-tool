"""Tell the admins when people added to a campaign lack data (Rakesh, 12 Nov 2026).

After people are enrolled, the campaign's people are counted for a missing phone, LinkedIn address or email (the People tab strip's rule; an email is blank or bounced). If any are missing:
one task on each admin's My Day (assigned to them, one open per campaign, its counts updated by later enrolments that day, opening the campaign's People tab with the missing filter on) and one
email to each admin (the notification rule, once a day per campaign, honouring the pause switch and the rule). Nothing at all when the counts are zero. The notice closes when an admin
starts a re-enrich on the campaign, when its people have been filled, and a new enrolment after that can raise a fresh one."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.notifications import events, service as notifications
from gtm.modules.notifications.vocabulary import CAMPAIGN_MISSING
from gtm.modules.outreach import system_tasks
from gtm.modules.outreach.system_tasks import tasks
from gtm.modules.prospect_runs import re_enrich
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.platform.identity import ADMIN_ROLES, UserRecord

log = logging.getLogger(__name__)
ACTION = "missing_data"  # the task's recommended_action
_p = ProspectRecord


def no_email():
    return or_(_p.email.is_(None), func.trim(_p.email) == "", _p.email_status == "bounced")


async def missing(session: AsyncSession, sequence_id: uuid.UUID) -> dict[str, int]:
    row = (await session.execute(
        select(func.count(func.distinct(_p.id)).filter(re_enrich.no_phone()), func.count(func.distinct(_p.id)).filter(re_enrich.no_linkedin()), func.count(func.distinct(_p.id)).filter(no_email()))
        .select_from(EnrollmentRecord).join(_p, _p.id == EnrollmentRecord.contact_id).where(re_enrich._in_play(sequence_id))
    )).one()  # fmt: skip
    return {"phone": row[0], "linkedin": row[1], "email": row[2]}


def line(found: dict[str, int]) -> str:
    return ", ".join(part for part in (f"{found['phone']} missing a phone" if found["phone"] else "", f"{found['linkedin']} missing LinkedIn" if found["linkedin"] else "", f"{found['email']} missing an email" if found["email"] else "") if part)


def _key(sequence_id: uuid.UUID, admin_id: uuid.UUID) -> str:
    return f"{ACTION}:{sequence_id}:{admin_id}"


async def admins(session: AsyncSession) -> list[uuid.UUID]:
    return list((await session.scalars(select(UserRecord.id).where(UserRecord.role.in_(tuple(ADMIN_ROLES)), UserRecord.is_active.is_(True)))).all())


async def resolve(session: AsyncSession, sequence_id: uuid.UUID, now: datetime, *, why: str = "completed") -> None:
    """Close every admin's open notice for this campaign."""
    await session.execute(update(tasks).where(tasks.c.system_key.like(f"{ACTION}:{sequence_id}:%"), tasks.c.status == "open").values(status=why, completed_at=now, updated_at=now))


async def after_enroll(session: AsyncSession, sequence_id: uuid.UUID, now: datetime) -> int:
    """Raise or update the notice for this campaign. Returns how many admins it reached. Never raises: enrolling must not fail because a notice couldn't be written."""
    try:
        sequence = await session.get(SequenceRecord, sequence_id)
        found = await missing(session, sequence_id)
        if sequence is None or not any(found.values()):
            await resolve(session, sequence_id, now)
            return 0
        reached = 0
        for admin_id in await admins(session):
            title = f"{sequence.name}: {line(found)}"
            body = "People in this campaign lack data. Open its People tab, where an admin can re-enrich them."
            payload = {"sequence_id": str(sequence_id), **found}
            made = await system_tasks.add(session, action=ACTION, title=title, description=body, entity_type="sequence", entity_id=sequence_id, assigned_to=admin_id, payload=payload, system_key=_key(sequence_id, admin_id), now=now)
            if made is None:  # one open notice: later enrolments update its counts
                await session.execute(update(tasks).where(tasks.c.system_key == _key(sequence_id, admin_id), tasks.c.status == "open").values(title=title[:500], description=body, action_payload=payload, updated_at=now))
            person = await events.person_of(session, admin_id)
            if person is not None:
                reached += await notifications.emit(session, CAMPAIGN_MISSING, {
                    "owner": {**person, "why": "You're an admin."}, "dedupe": f"missing:{sequence_id}:{admin_id}:{now:%Y%m%d}",
                    "tokens": {"campaign": sequence.name, "counts": line(found), "phone": str(found["phone"]), "linkedin": str(found["linkedin"]), "email": str(found["email"]), "url": events.crm_url(f"/sequences/{sequence_id}?tab=people&missing={'phone' if found['phone'] else 'linkedin'}")},
                }, now)  # fmt: skip
        await session.commit()
        return reached
    except Exception:  # noqa: BLE001
        log.exception("couldn't raise the missing-data notice for campaign %s", sequence_id)
        await session.rollback()
        return 0

