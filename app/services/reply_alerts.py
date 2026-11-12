"""Tell people a prospect replied, as the reply arrives: the "A prospect replied" alert rule (gtm.modules.alerts.replies)
decides who, and this delivers it to the bell and the phone like every other alert. Never fails the capture it rides on."""
from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform import workspace

logger = logging.getLogger(__name__)


async def _campaign_side(session: AsyncSession, contact_id: UUID) -> str | None:
    """The workspace of the person's latest campaign, read across both workspaces; None when they never had one."""
    from sqlalchemy import select

    from gtm.modules.sequences.models import EnrollmentRecord

    return await session.scalar(
        select(EnrollmentRecord.workspace).where(EnrollmentRecord.contact_id == contact_id).order_by(EnrollmentRecord.enrolled_at.desc()).limit(1).execution_options(**workspace.ALL_WORKSPACES)
    )


def people_on(msg) -> tuple[str, ...]:
    """Everyone a mailbox saw on a message: From, To and Cc."""
    return tuple(a for a in (msg.from_addr, *(msg.to_addrs or []), *(msg.cc_addrs or [])) if a)


def reply_key(msg, contact_id: UUID) -> str:
    """What names a mailbox reply, so it's told once however many teammates' mailboxes sync it."""
    return msg.message_id or f"{contact_id}:{msg.thread_id or ''}:{msg.date or ''}"


async def tell_about_reply(session: AsyncSession, *, contact_id: UUID, received_by: UUID | None, key: str,
                           subject: str | None = None, text: str | None = None, skip: tuple[UUID, ...] = (),
                           on_email: tuple[str, ...] | None = None) -> int:  # fmt: skip
    """Queue the reply alerts in the caller's transaction (it commits them with the reply). Returns how many. ``on_email``:
    who a mailbox saw on the reply, so only they hear (gtm.modules.alerts.replies)."""
    from app.services.notifications import create_notification
    from gtm.modules.alerts.replies import reply_alerts

    try:
        async with session.begin_nested():
            alerts = await reply_alerts(session, contact_id=contact_id, received_by=received_by, key=key, subject=subject, text=text, skip=skip, on_email=on_email)
            side = await _campaign_side(session, contact_id) if alerts else None
            partners = await workspace.partnerships_team(session) if side == workspace.PARTNER else set()
            for alert in alerts:
                # A reply to a partner campaign is Partnerships' to read, for the partnerships team; anyone else (a sales lead on the rule's list) keeps it in Sales, where they can see it.
                await create_notification(session, user_id=alert.user_id, type=alert.kind, title=alert.title, body=alert.body,
                                          action_payload=alert.payload, dedup_key=alert.dedup_key, commit=False,
                                          workspace=workspace.PARTNER if alert.user_id in partners else None)  # fmt: skip
        return len(alerts)
    except Exception:
        logger.exception("Couldn't send the reply alert for %s", contact_id)
        return 0
