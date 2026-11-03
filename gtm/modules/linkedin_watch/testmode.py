"""Test mode for the LinkedIn flow (spec 47.9 B10): a known set of posts an admin can put through the real sorting and routing, and take away again.

Test posts, and every item they make, are marked. Real lists don't show them unless an admin asks, no intent signal is made from them, they stay out of
the weekly digest, and one click archives them all. Nothing is deleted. A test post is never merged with a real one, even when it's the same post on LinkedIn.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_watch import digest, posts, watchlist
from gtm.modules.linkedin_watch.models import EngageItemRecord, PostRecord, WatchProfileRecord
from gtm.modules.linkedin_watch.schemas import TestArchived, WatchResults, WatchResultsTaken
from gtm.modules.linkedin_watch.vocabulary import ENGAGED_AS, RAKESH_EMAIL, WATCH
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.identity import ADMIN_ROLES, UserRecord


async def _admin(session: AsyncSession, user_id: uuid.UUID) -> None:
    user = await session.get(UserRecord, user_id)
    if user is None or user.role not in ADMIN_ROLES:
        raise Forbidden("Test posts are for admins.")


async def inject(session: AsyncSession, user_id: uuid.UUID, body: WatchResults, now: datetime) -> WatchResultsTaken:
    """Test posts as if one watched profile had commented on them. They're live, never a baseline, and the profile's own read position isn't touched."""
    await _admin(session, user_id)
    profile = await session.get(WatchProfileRecord, body.profile_id) if body.profile_id else None
    if profile is None and body.profile_url:
        profile = await session.scalar(select(WatchProfileRecord).where(WatchProfileRecord.slug == watchlist.normalized(body.profile_url)[0]))
    if profile is None:
        raise NotFound("That profile isn't on the watch list.")
    new_posts = engagements = 0
    for seen in body.posts:
        pid = posts.post_id_of(seen.post_url, seen.post_id)
        post, created = await posts.store_post(
            session, post_url=seen.post_url, post_id=f"test:{pid}"[:64] if pid else None, author_name=seen.post_author_name, author_url=seen.post_author_url, author_headline=seen.post_author_headline,
            author_company=seen.post_author_company, text=seen.post_text_snippet, post_age=seen.post_age, now=now, is_test=True,
        )  # fmt: skip
        new_posts += created
        engagements += await posts.add_engagement(
            session, post, who_name=profile.name, who_url=profile.profile_url, who_company=profile.company, kind=ENGAGED_AS[profile.type], comment=seen.competitor_comment_snippet,
            source=WATCH, now=now, profile_id=profile.id, baseline=False, comment_age=seen.comment_age,
        )  # fmt: skip
    await session.commit()
    return WatchResultsTaken(posts=len(body.posts), new_posts=new_posts, engagements=engagements)


async def send_digest(session: AsyncSession, now: datetime) -> int:
    """A digest made only from test posts, to Rakesh alone."""
    queued = await digest.send(session, now, test_email=RAKESH_EMAIL)
    await session.commit()
    return queued


async def archive(session: AsyncSession, actor_id: uuid.UUID, now: datetime) -> TestArchived:
    """Every test post put away, and every test item closed. Nothing is deleted, and the real ones aren't touched."""
    items = (await session.execute(
        update(EngageItemRecord).where(EngageItemRecord.is_test.is_(True), EngageItemRecord.closed_at.is_(None)).values(closed_at=now, closed_how="archived", closed_by_id=actor_id)
    )).rowcount or 0  # fmt: skip
    found = (await session.execute(update(PostRecord).where(PostRecord.is_test.is_(True), PostRecord.archived_at.is_(None)).values(archived_at=now))).rowcount or 0
    await session.commit()
    return TestArchived(posts=found, items=items)
