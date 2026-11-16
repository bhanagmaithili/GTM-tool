"""The card creator: turns one thread the community scout found into a community card for the suggested answerer, once.

A thread is the same thread by its link (host in lower case, no #fragment, no trailing slash), so a thread already on a card, answered or skipped or still open, is never added again.
The card goes to, in order: the answerer the finding names, the answerer the watch list names for that community, the scout audit's named owner (else channel owner), else nobody
(the card is still made and shows in the unassigned list). The card's task is the answerer's Marketing task, like a card made by hand. Nothing is posted.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.community_cards import service as card_service
from gtm.modules.community_cards.models import CommunityCardRecord as Card
from gtm.modules.community_watch import service as watch_service
from gtm.modules.community_watch.models import CommunityWatchRecord as Watch

PLATFORMS = {"subreddit": "reddit", "reddit": "reddit", "forum": "forum", "slack": "slack", "linkedin": "linkedin"}


@dataclass
class MadeCard:
    card: Card
    created: bool  # False: the thread was already on a card


def same_thread(url: str) -> str:
    """The thread's link in one shape, so a repeat with a trailing slash or a #fragment is found."""
    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), parts.query, ""))


async def existing(session: AsyncSession, link: str) -> Card | None:
    key = same_thread(link)
    options = {link, key, key + "/"}
    found = await session.scalar(select(Card).where(Card.thread_url.in_(options)).order_by(Card.created_at).limit(1))
    if found is not None:
        return found
    for row in await session.scalars(select(Card).where(func.lower(Card.thread_url).like(f"%{urlsplit(key).netloc.lower()}%")).limit(2000)):  # a link saved with other casing or a #fragment
        if same_thread(row.thread_url) == key:
            return row
    return None


async def watch_for(session: AsyncSession, community: str | None) -> Watch | None:
    """The watch list entry a finding names (by its name, or by its link), if any."""
    text = (community or "").strip()
    if not text:
        return None
    entry = await session.scalar(select(Watch).where(func.lower(Watch.name) == text.lower()))
    if entry is not None:
        return entry
    key = same_thread(text) if text.startswith("http") else None
    if key:
        for row in await session.scalars(select(Watch)):
            if same_thread(row.url) == key:
                return row
    return None


async def _named(session: AsyncSession, who: Any) -> uuid.UUID | None:
    """A person (user id) or a role (named_answerer, product) in a finding; only an active Marketing person counts."""
    from gtm.modules.content import chains, roles
    from gtm.modules.intent.reply_tasks import in_marketing

    text = str(who or "").strip()
    if not text:
        return None
    try:
        user_id: uuid.UUID | None = uuid.UUID(text)
    except ValueError:
        user_id = await roles.resolve(session, text, holders=await chains.holders(session)) if text in ("named_answerer", "product") else None
    return user_id if user_id and await in_marketing(session, user_id) is not None else None


async def create_card(
    session: AsyncSession, *, thread_url: str, title: str, community: str | None = None, suggested_answerer: Any = None, question: str | None = None, platform: str | None = None,
    asked_by: str | None = None, suggested_reply: str | None = None, audit: Any = None, by: uuid.UUID | None = None,
) -> MadeCard | None:
    """One found thread -> one card. None when the link is not a usable web link (the finding is kept as a finding only)."""
    try:
        link = card_service.web_link(thread_url or "", "thread")
    except Exception:  # noqa: BLE001
        return None
    found = await existing(session, link)
    if found is not None:
        return MadeCard(found, False)
    entry = await watch_for(session, community)
    owner = await _named(session, suggested_answerer)
    if owner is None and entry is not None:
        owner = await _named(session, await watch_service.answerer_of(session, entry))
    if owner is None and audit is not None:
        from gtm.modules.marketing_plan import findings

        owner = await findings.owner_for(session, audit, None, by)
    word = (platform or (entry.kind if entry else "") or "other").lower()
    card = Card(platform=PLATFORMS.get(word, "other"), thread_url=link, asked_by_name=((asked_by or "").strip()[:200] or None), question=((question or title or "").strip() or link)[:5000],
                suggested_reply=((suggested_reply or "").strip() or None), owner_id=owner, watch_id=entry.id if entry else None, status="new", created_by_id=by)  # fmt: skip
    session.add(card)
    await session.flush()
    if owner is not None:
        await card_service.open_task(session, card, None)
    return MadeCard(card, True)
