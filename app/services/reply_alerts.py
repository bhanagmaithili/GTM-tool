"""Tell people a prospect replied, as the reply arrives: the "A prospect replied" alert rule (gtm.modules.alerts.replies)
decides who, and this delivers it to the bell and the phone like every other alert. Never fails the capture it rides on."""
from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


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
            for alert in alerts:
                await create_notification(session, user_id=alert.user_id, type=alert.kind, title=alert.title, body=alert.body,
                                          action_payload=alert.payload, dedup_key=alert.dedup_key, commit=False)  # fmt: skip
        return len(alerts)
    except Exception:
        logger.exception("Couldn't send the reply alert for %s", contact_id)
        return 0
