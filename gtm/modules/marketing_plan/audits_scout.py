"""The community scout (marketing.community_scout): a daily Studio run over the watch list that turns each question it finds into a community card.

Each finding is {title, detail, thread_url, community?, platform?, question?, suggested_reply?, asked_by?, suggested_answerer?}. The card is made by the community watch list's card creator
(gtm.modules.community_watch.cards): a thread already on a card (by link) is never added twice, and the card goes to the suggested answerer (the finding's, else the watch list's for that
community, else the audit's named owner, else the channel owner, else nobody and it shows in the unassigned list). Nothing is posted anywhere.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan.audit_models import AuditRecord

KEY = "community_scout"
PLATFORMS = ("reddit", "slack", "linkedin", "forum", "other")


async def card_for(session: AsyncSession, audit: AuditRecord, raw: dict[str, Any], by: uuid.UUID | None) -> uuid.UUID | None:
    """The card's task id for one found thread (the existing card's when the thread is already known), or None when the finding names no usable link."""
    from gtm.modules.community_watch import cards, relevance

    entry = await cards.watch_for(session, raw.get("community") or raw.get("channel"))
    said = " ".join(str(raw.get(k) or "") for k in ("title", "question", "detail"))
    if entry is not None and not relevance.relevant(said, entry.keywords):  # a thread that is about none of the community's topics never becomes a card (an unrelated one gets through otherwise); one already on a card stays
        known = await cards.existing(session, str(raw.get("thread_url") or "")) if raw.get("thread_url") else None
        return known.task_id if known is not None else None
    made = await cards.create_card(
        session, thread_url=str(raw.get("thread_url") or ""), title=str(raw.get("title") or ""), community=raw.get("community") or raw.get("channel"), suggested_answerer=raw.get("suggested_answerer"),
        question=str(raw.get("question") or raw.get("detail") or raw.get("title") or ""), platform=raw.get("platform"), asked_by=raw.get("asked_by"), suggested_reply=raw.get("suggested_reply"), audit=audit, by=by)  # fmt: skip
    return made.card.task_id if made else None
