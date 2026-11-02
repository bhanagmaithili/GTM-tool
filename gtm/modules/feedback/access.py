"""Who can use the Feedback board: three named lists, and only an approver can change them.

A permission couldn't say this, as admin-level people hold every permission, and it isn't the "Feedback received" rule, as any admin
can edit that and adding yourself to a notice shouldn't open the board. Someone also has to be admin-level, so a list can't reach a rep.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.feedback.models import FeedbackSettingsRecord
from gtm.modules.feedback.schemas import FeedbackAccessBody, FeedbackAccessView
from gtm.modules.notifications.settings import clean_emails
from gtm.platform import access_log
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.identity import ADMIN_ROLES, UserRecord


@dataclass(frozen=True)
class Access:
    see: bool = False
    review: bool = False
    approve: bool = False


async def load(session: AsyncSession) -> FeedbackSettingsRecord:
    row = await session.get(FeedbackSettingsRecord, 1)
    if row is None:
        row = FeedbackSettingsRecord(id=1, viewers=[], reviewers=[], approvers=[])
        session.add(row)
        await session.flush()
    return row


async def access_of(session: AsyncSession, actor: Actor) -> Access:
    """Signed in as themselves, admin-level and named: someone viewing as a reviewer doesn't get their board."""
    if actor.impersonated_by or not actor.is_admin:
        return Access()
    row = await load(session)
    email = actor.email.lower()
    approve = email in clean_emails(row.approvers)
    review = approve or email in clean_emails(row.reviewers)
    return Access(see=review or email in clean_emails(row.viewers), review=review, approve=approve)


async def _admins_among(session: AsyncSession, emails: set[str]) -> dict[str, uuid.UUID]:
    if not emails:
        return {}
    rows = await session.execute(select(func.lower(UserRecord.email), UserRecord.id).where(func.lower(UserRecord.email).in_(emails), UserRecord.is_active.is_(True), UserRecord.role.in_(ADMIN_ROLES)))
    return dict(rows.tuples().all())


async def approver_ids(session: AsyncSession) -> list[uuid.UUID]:
    """The approvers who can act today."""
    emails = clean_emails((await load(session)).approvers)
    found = await _admins_among(session, set(emails))
    return [found[email] for email in emails if email in found]


async def view(session: AsyncSession, access: Access) -> FeedbackAccessView:
    row = await load(session)
    return FeedbackAccessView(viewers=clean_emails(row.viewers), reviewers=clean_emails(row.reviewers), approvers=clean_emails(row.approvers), can_edit=access.approve, ai_read_enabled=row.ai_read_enabled)


async def save(session: AsyncSession, actor: Actor, access: Access, body: FeedbackAccessBody, now: datetime) -> FeedbackAccessView:
    if not access.approve:
        raise Forbidden("Only an approver can change who uses the board.")
    viewers, reviewers, approvers = clean_emails(body.viewers), clean_emails(body.reviewers), clean_emails(body.approvers)
    if not approvers:
        raise Unprocessable("Someone has to be able to approve.")
    named = {*viewers, *reviewers, *approvers}
    known = await _admins_among(session, named)
    missing = sorted(named - set(known))
    if missing:
        raise Unprocessable(f"Only active admin-level people can use the board, and {', '.join(missing)} isn't one.")
    row = await load(session)
    before = {"viewers": clean_emails(row.viewers), "reviewers": clean_emails(row.reviewers), "approvers": clean_emails(row.approvers)}
    after = {"viewers": viewers, "reviewers": reviewers, "approvers": approvers}
    if before != after:
        row.viewers, row.reviewers, row.approvers, row.updated_by_id, row.updated_at = viewers, reviewers, approvers, actor.user_id, now
        await access_log.record(session, actor_id=actor.user_id, action="feedback_access", target_type="feedback_settings", target_id="1", summary=f"Approvers: {', '.join(approvers)}. Reviewers: {', '.join(reviewers) or 'none'}. Can see: {', '.join(viewers) or 'none'}.", detail={"before": before, "after": after})
    await session.commit()
    return await view(session, Access(see=True, review=True, approve=True))


async def set_ai_read(session: AsyncSession, actor: Actor, access: Access, enabled: bool, now: datetime) -> FeedbackAccessView:
    """It costs a little on every piece of feedback, so it's an approver's call, and it's logged."""
    if not access.approve:
        raise Forbidden("Only an approver can turn the AI read on or off.")
    row = await load(session)
    if row.ai_read_enabled != enabled:
        row.ai_read_enabled, row.updated_by_id, row.updated_at = enabled, actor.user_id, now
        await access_log.record(session, actor_id=actor.user_id, action="feedback_ai_read", target_type="feedback_settings", target_id="1", summary=f"Turned the AI read of feedback {'on' if enabled else 'off'}", detail={"enabled": enabled})
    await session.commit()
    return await view(session, access)
