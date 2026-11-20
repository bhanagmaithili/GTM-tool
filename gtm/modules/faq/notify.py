"""Tells the people who approve FAQs that suggestions are waiting: one bell each (and so one My day item), never one per suggestion.

Who is told depends on where a suggestion came from (``audience``): Sales ones go to every admin-level person and anyone holding ``review_sales_sourcing``; Partnerships ones (added_via ``*_partner``) to admins and holders of ``review_partner_faq``; ``*_mixed`` ones to both. Each person gets one bell, counting only the suggestions they may review. The kind is ``faq_suggestion``.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.faq import audience
from gtm.modules.faq.models import FaqSuggestionRecord
from gtm.modules.inbox.service import NOTIFICATIONS
from gtm.platform.identity import ADMIN_ROLES, UserRecord, capabilities_for

KIND = "faq_suggestion"
URL = "/settings/faqs?tab=suggestions"
EDITOR = audience.SALES  # the same permission service.EDITOR names


async def groups(session: AsyncSession) -> dict[uuid.UUID, frozenset[str]]:
    """Each active reviewer and which review groups ("sales", "partner") they belong to. Admins are in both; people in neither are left out."""
    people = (await session.execute(select(UserRecord.id, UserRecord.role).where(UserRecord.is_active.is_(True)))).all()
    found = {}
    for uid, role in people:
        mine = frozenset(audience.CAPABILITY) if role in ADMIN_ROLES else audience.held((await capabilities_for(session, role, uid)).__contains__)
        if mine:
            found[uid] = mine
    return found


async def reviewers(session: AsyncSession, group: str | None = None) -> list[uuid.UUID]:
    """Everyone who reviews any FAQ suggestion, or only the members of one group ("sales" or "partner")."""
    return [uid for uid, mine in (await groups(session)).items() if group is None or group in mine]


async def tell(session: AsyncSession, now: datetime, *, workspace: str = "sales", skip: uuid.UUID | None = None) -> int:
    """One open notification per reviewer per day: a new batch the same day, or one already waiting unread, only updates its count. Returns how many were written or refreshed."""
    n = NOTIFICATIONS.c
    pending = (await session.execute(select(FaqSuggestionRecord.added_via, FaqSuggestionRecord.workspace).where(FaqSuggestionRecord.status == "pending"))).all()
    if not pending:
        return 0
    body = "Questions clients asked, with the answers reps gave. Read them on Settings → FAQs and accept, merge or dismiss each."
    touched = 0
    for user_id, mine in (await groups(session)).items():
        waiting = sum(1 for via, ws in pending if audience.sees(mine, via, ws))
        if user_id == skip or not waiting:
            continue
        title = f"{waiting} new FAQ suggestion{'s' if waiting != 1 else ''} to review"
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
