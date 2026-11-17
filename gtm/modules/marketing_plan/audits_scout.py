"""The community scout (marketing.community_scout): a daily Studio run over the watch list that turns each question it finds into a community card.

Each finding is {title, detail, thread_url, platform?, question?, suggested_reply?, asked_by?}. A thread already on a card (by link) is never added twice. The card goes to the
audit's named owner when there is one who works in Marketing, else the channel owner, else the person who ran it; if nobody is found the card is made without an owner and
shows in the unassigned list. Nothing is posted anywhere.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.community_cards import service
from gtm.modules.community_cards.models import CommunityCardRecord as Card
from gtm.modules.marketing_plan.audit_models import AuditRecord

KEY = "community_scout"
PLATFORMS = ("reddit", "slack", "linkedin", "forum", "other")


async def card_for(session: AsyncSession, audit: AuditRecord, raw: dict[str, Any], by: uuid.UUID | None) -> uuid.UUID | None:
    """The card (and its task) for one found thread; the card's task id, or None when the finding names no usable link."""
    try:
        link = service.web_link(str(raw.get("thread_url") or ""), "thread")
    except Exception:  # noqa: BLE001  a finding without a usable link is kept as a finding only
        return None
    existing = await session.scalar(select(Card).where(Card.thread_url == link))
    if existing is not None:
        return existing.task_id
    from gtm.modules.marketing_plan import findings

    owner = await findings.owner_for(session, audit, raw.get("channel"), by)
    platform = str(raw.get("platform") or "other").lower()
    question = str(raw.get("question") or raw.get("detail") or raw.get("title") or "").strip()
    card = Card(platform=platform if platform in PLATFORMS else "other", thread_url=link, asked_by_name=(str(raw.get("asked_by") or "").strip()[:200] or None), question=question[:5000],
                suggested_reply=(str(raw.get("suggested_reply") or "").strip() or None), owner_id=owner, status="new", created_by_id=by)
    session.add(card)
    await session.flush()
    if owner is not None:
        await service.open_task(session, card, None)
    return card.task_id
