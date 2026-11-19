"""Tells the people who approve FAQs that suggestions are waiting: one bell each (and so one My day item), never one per suggestion.

Who approves is who may edit FAQs (``service.EDITOR``): every admin-level person, and anyone given that permission. The kind is ``faq_suggestion``.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.faq.models import FaqSuggestionRecord
from gtm.modules.inbox.service import NOTIFICATIONS
from gtm.platform.identity import ADMIN_ROLES, UserRecord, capabilities_for

KIND = "faq_suggestion"
URL = "/settings/faqs?tab=suggestions"
EDITOR = "review_sales_sourcing"  # the same permission service.EDITOR names


async def reviewers(session: AsyncSession) -> list[uuid.UUID]:
    people = (await session.execute(select(UserRecord.id, UserRecord.role).where(UserRecord.is_active.is_(True)))).all()
    return [uid for uid, role in people if role in ADMIN_ROLES or EDITOR in await capabilities_for(session, role, uid)]


async def tell(session: AsyncSession, now: datetime, *, workspace: str = "sales", skip: uuid.UUID | None = None) -> int:
    """One open notification per reviewer per day: a new batch the same day, or one already waiting unread, only updates its count. Returns how many were written or refreshed."""
    n = NOTIFICATIONS.c
    waiting = int(await session.scalar(select(func.count()).select_from(FaqSuggestionRecord).where(FaqSuggestionRecord.status == "pending")) or 0)
    if not waiting:
        return 0
    title = f"{waiting} new FAQ suggestion{'s' if waiting != 1 else ''} to review"
    body = "Questions clients asked, with the answers reps gave. Read them on Settings → FAQs and accept, merge or dismiss each."
    touched = 0
    for user_id in await reviewers(session):
        if user_id == skip:
            continue
        key = f"{KIND}:{now.date().isoformat()}:{user_id}"
        open_unread = (n.user_id == user_id, n.type == KIND, n.dismissed_at.is_(None), n.accepted_at.is_(None), n.read_at.is_(None))
        existing = await session.scalar(select(n.id).where(*open_unread).limit(1))
        if existing is not None:
            await session.execute(update(NOTIFICATIONS).where(n.id == existing).values(title=title, updated_at=now))
        elif await session.scalar(select(n.id).where(n.user_id == user_id, n.dedup_key == key).limit(1)) is None:
            await session.execute(NOTIFICATIONS.insert().values(id=uuid.uuid4(), user_id=user_id, type=KIND, title=title, body=body, action_payload={"url": URL}, dedup_key=key, workspace=workspace, created_at=now, updated_at=now))
        else:
            continue  # read or done today already: not again today
        touched += 1
    return touched
