"""A LinkedIn message that has waited for an acceptance too long is ended (Rakesh, 12 Nov 2026)."""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.models import LinkedInSeenRecord
from gtm.modules.outreach import linkedin_rules
from gtm.modules.outreach.models import ContactLinkedInLinkRecord as _l
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.modules.sequences.vocabulary import LINKEDIN_CONNECTED, OPEN_ENROLLMENT

log = logging.getLogger(__name__)
# Days after the invitation went, with no acceptance, before the message waiting on it is ended.
NOT_ACCEPTED_AFTER_DAYS = 30
_e, _r = EnrollmentRecord, RunRecord


def _sent_on(link_at: datetime | None, seen_on: date | None) -> datetime | None:
    """The oldest evidence of when the invitation went: the pending link's last update, or the day Watchtower read on LinkedIn."""
    found = [at for at in (link_at, datetime.combine(seen_on, time.min) if seen_on else None) if at is not None]
    return min(found) if found else None


async def _expire(session: AsyncSession, now: datetime) -> int:
    cutoff = now - timedelta(days=NOT_ACCEPTED_AFTER_DAYS)
    waiting = (await session.execute(
        select(_r, _e.contact_id, _e.sender_id, ProspectRecord.linkedin_status).join(_e, _e.id == _r.enrollment_id).join(ProspectRecord, ProspectRecord.id == _e.contact_id)
        .where(_r.status == "skipped", _r.outcome == linkedin_rules.WAITING_ACCEPT, _e.status.in_((*OPEN_ENROLLMENT, "completed")))
    )).all()  # fmt: skip
    if not waiting:
        return 0
    contacts = {contact for _run, contact, _rep, _logged in waiting}
    links = {(row.contact_id, row.user_id): row for row in (await session.execute(select(_l.contact_id, _l.user_id, _l.status, _l.updated_at).where(_l.contact_id.in_(contacts)))).all()}
    invites = {(row.contact_id, row.rep_user_id): row.day for row in (await session.execute(
        select(LinkedInSeenRecord.contact_id, LinkedInSeenRecord.rep_user_id, func.min(LinkedInSeenRecord.event_on).label("day"))
        .where(LinkedInSeenRecord.contact_id.in_(contacts), LinkedInSeenRecord.kind == "invite").group_by(LinkedInSeenRecord.contact_id, LinkedInSeenRecord.rep_user_id)))}  # fmt: skip
    ended = 0
    for run, contact, rep, logged in waiting:
        link = links.get((contact, rep))
        if (link is not None and link.status in linkedin_rules.CONNECTED_OR_LATER) or (logged or "").lower() in LINKEDIN_CONNECTED:
            continue  # They accepted (read by Watchtower, or logged by hand): it comes back through the acceptance, not out of the campaign.
        # With no evidence of when the invitation went (or none sent yet), the 30 days run from when the message started waiting.
        sent = _sent_on(link.updated_at if link else None, invites.get((contact, rep))) or run.created_at
        if sent is None or sent >= cutoff:
            continue
        run.status, run.outcome, run.done_at, run.updated_at = "skipped", linkedin_rules.NOT_ACCEPTED, now, now
        ended += 1
    return ended


async def expire_waiting(session: AsyncSession, now: datetime) -> int:
    """End each message still waiting for an acceptance whose invitation went more than NOT_ACCEPTED_AFTER_DAYS ago. Returns how many ended. Never raises: the minute's other work goes on."""
    try:
        async with session.begin_nested():
            ended = await _expire(session, now)
    except Exception:  # noqa: BLE001
        log.exception("couldn't end the messages that were never accepted")
        return 0
    if ended:
        await session.commit()
    return ended
