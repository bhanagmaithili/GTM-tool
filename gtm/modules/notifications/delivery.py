"""What the tick needs to deliver: rows to claim, and how each ended. The sending itself is the classic app's, as Gmail lives there."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import google_chat
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import ChatSpaceRecord, NotificationRuleRecord, NotificationSendRecord
from gtm.modules.notifications.vocabulary import DEMOS, DEMOS_RULE, MAX_ATTEMPTS
from gtm.platform.types import utc_now_naive

_s = NotificationSendRecord
_BATCH = 50
# A row left "sending" this long means a worker died mid-send. It isn't retried, as the post may have gone.
_LOST_AFTER = timedelta(minutes=15)


async def claim_next(session: AsyncSession, seen: set[uuid.UUID]) -> NotificationSendRecord | None:
    """The next row to send, marked so nothing else sends it too, and committed before anything leaves the building."""
    row = await session.scalar(select(_s).where(_s.status == "pending", _s.id.not_in(seen) if seen else True).order_by(_s.created_at, _s.id).limit(1).with_for_update(skip_locked=True))
    if row is None:
        await session.commit()
        return None
    row.status, row.attempts = "sending", row.attempts + 1
    await session.commit()
    return row


async def skip_while_paused(session: AsyncSession) -> None:
    """A pause stops what's already queued too. A test someone has just pressed still goes."""
    await session.execute(update(_s).where(_s.status == "pending", _s.is_test.is_(False)).values(status="skipped", error="Notifications are paused."))
    await session.commit()


def batch_size() -> int:
    return _BATCH


async def fail_lost(session: AsyncSession, now: datetime) -> None:
    await session.execute(update(_s).where(_s.status == "sending", _s.created_at < now - _LOST_AFTER, _s.sent_at.is_(None)).values(status="failed", error="The worker stopped while sending this, so it may or may not have gone."))
    await session.commit()


def finished(row: NotificationSendRecord, status: str, error: str | None, now: datetime) -> None:
    row.status, row.error = status, error
    if status == "sent":
        row.sent_at = now


def try_again_or_fail(row: NotificationSendRecord, error: str) -> None:
    row.status, row.error = ("failed" if row.attempts >= MAX_ATTEMPTS else "pending"), error


async def chat_target(session: AsyncSession, row: NotificationSendRecord) -> tuple[str | None, str | None]:
    """The webhook to post to, or why this can't be posted anywhere."""
    space = await session.get(ChatSpaceRecord, row.chat_space_id) if row.chat_space_id else None
    problem = notification_settings.can_post(space)
    if problem:
        return None, problem
    url = notification_settings.webhook_of(space)
    if not google_chat.allowed_here(url):
        return None, "Not posted: outside production, only allowlisted chat spaces hear anything."
    return url, None


async def demos_webhook(session: AsyncSession) -> str | None:
    rule = await session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == DEMOS_RULE))
    space = await session.get(ChatSpaceRecord, rule.chat_space_id) if rule and rule.chat_space_id else None
    if space is None or not space.enabled:
        return None
    return notification_settings.webhook_of(space)


async def log_demos(session: AsyncSession, text: str, status: str, error: str | None = None, decisions: list[str] | None = None) -> None:
    rule = await session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == DEMOS_RULE))
    now = utc_now_naive()
    session.add(_s(
        id=uuid.uuid4(), rule_id=rule.id if rule else None, rule_name=rule.name if rule else "Demos tomorrow digest", event=DEMOS, channel="chat", chat_space_id=rule.chat_space_id if rule else None, recipients=[], body=text, payload={"why": decisions} if decisions else {}, status=status, error=error,
        sent_at=now if status == "sent" else None, created_at=now,
    ))  # fmt: skip
    await session.commit()
