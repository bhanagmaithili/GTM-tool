"""The one call the outreach inbox sync makes for every reply or bounce to someone in the CRM: keep and sort it. It runs inside its own savepoint and never raises, so a problem here can never stop the sync, a sequence or a bounce from being handled the way it always was."""
from __future__ import annotations

import logging
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.email_replies import service
from gtm.platform.identity import UserRecord

logger = logging.getLogger(__name__)


def _when(raw: str, fallback: datetime) -> datetime:
    try:
        parsed = parsedate_to_datetime(raw)
        return parsed.astimezone(None).replace(tzinfo=None) if parsed.tzinfo else parsed
    except (TypeError, ValueError):
        return fallback


async def keep(session: AsyncSession, inbox: Any, message: Any, *, draft: Any, sender: str, now: datetime, is_bounce: bool = False) -> None:
    try:
        owner = await session.get(UserRecord, inbox.user_id)
        kind = "ae" if owner is not None and str(owner.role or "").startswith("ae") else "sdr"
        async with session.begin_nested():
            await service.record(
                session, mailbox_kind=kind, owner_id=inbox.user_id, message_id=message.id, thread_id=message.thread_id, sender=sender, subject=message.header("subject"), answered_subject=getattr(draft, "subject", None),
                headers=dict(message.headers or {}), text=message.text or "", received_at=_when(message.header("date"), now), now=now, is_bounce_report=is_bounce,
            )  # fmt: skip
    except Exception:  # noqa: BLE001 - keeping a reply is an addition: whatever goes wrong here, the sync carries on as before
        logger.exception("Could not keep a reply for sorting")
