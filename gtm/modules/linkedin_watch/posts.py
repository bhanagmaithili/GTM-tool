"""The post store (spec 47.1): every post once, with every engagement on it, from Watchtower's competitor watch and from Signado.

One post shows on LinkedIn under an activity id and a ugcPost id, so it's matched on its id, or else on its author and the start of its text.
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_watch import watchlist
from gtm.modules.linkedin_watch.models import EngagementRecord, PostRecord, WatchProfileRecord
from gtm.modules.linkedin_watch.schemas import WatchedProfile, WatchedProfiles, WatchResults, WatchResultsTaken
from gtm.modules.linkedin_watch.vocabulary import ENGAGED_AS, POST_URN, PROFILE_URL, SIGNADO, WATCH, age_of
from gtm.platform.errors import Forbidden, NotFound

_p = WatchProfileRecord


def post_id_of(post_url: str | None, given: str | None = None) -> str | None:
    if given:
        return given.strip()[:64]
    found = POST_URN.search(post_url or "")
    return f"{found[1].lower()}:{found[2]}" if found else None


def _person_key(url: str | None) -> str:
    found = PROFILE_URL.search(url or "")
    return found[1].lower() if found else (url or "").strip().lower().rstrip("/")


def author_key(author_url: str | None, text: str | None, salt: str = "") -> str | None:
    """A test post is salted, so it never matches a real one by its author and text."""
    words = " ".join((text or "").lower().split())[:120]
    if not author_url or not words:
        return None
    return hashlib.sha256(f"{salt}{_person_key(author_url)}|{words}".encode()).hexdigest()


async def store_post(session: AsyncSession, *, post_url: str | None, post_id: str | None, author_name: str | None, author_url: str | None, author_headline: str | None,
                     author_company: str | None, text: str | None, post_age: str | None, now: datetime, is_test: bool = False) -> tuple[PostRecord, bool]:  # fmt: skip
    """The post, found or kept. Second is whether it's new."""
    pid, akey = post_id_of(post_url, post_id), author_key(author_url, text, "test|" if is_test else "")
    matches = [clause for clause in ((PostRecord.post_id == pid) if pid else None, (PostRecord.author_key == akey) if akey else None) if clause is not None]
    found = await session.scalar(select(PostRecord).where(or_(*matches)).limit(1)) if matches else None
    if found is not None:
        # Whatever the first sighting didn't have, a later one fills in.
        for key, value in (("post_url", post_url), ("author_headline", author_headline), ("author_company", author_company), ("post_id", pid)):
            if value and not getattr(found, key):
                setattr(found, key, value)
        return found, False
    post = PostRecord(
        post_id=pid, author_key=akey, post_url=post_url, author_name=author_name, author_url=author_url, author_headline=author_headline, author_company=author_company,
        text_snippet=(text or "")[:5000] or None, post_age=post_age, first_seen_at=now, is_test=is_test,
    )  # fmt: skip
    session.add(post)
    await session.flush()
    return post, True


async def add_engagement(session: AsyncSession, post: PostRecord, *, who_name: str | None, who_url: str | None, who_company: str | None, kind: str, comment: str | None, source: str,
                         now: datetime, profile_id: uuid.UUID | None = None, signal_id: uuid.UUID | None = None, baseline: bool = False, comment_age: str | None = None) -> bool:  # fmt: skip
    done = await session.execute(insert(EngagementRecord).values(
        id=uuid.uuid4(), post_ref=post.id, who_name=who_name, who_url=who_url, who_company=who_company, kind=kind, comment_snippet=(comment or "")[:5000] or None, source=source,
        watch_profile_id=profile_id, signal_id=signal_id, baseline=baseline, comment_age=comment_age, seen_at=now,
    ).on_conflict_do_nothing(constraint="uq_post_engagement_who"))  # fmt: skip
    return bool(done.rowcount)


async def watched_for(session: AsyncSession, rep_id: uuid.UUID) -> WatchedProfiles:
    """What Watchtower reads, as the list is now. Only the chosen reader's Watchtower gets any (47.8)."""
    if await watchlist.reader_id(session) != rep_id:
        return WatchedProfiles(profiles=[])
    rows = (await session.scalars(select(_p).where(_p.active.is_(True), _p.archived_at.is_(None)).order_by(_p.created_at).limit(watchlist.MAX_ACTIVE))).all()
    return WatchedProfiles(profiles=[WatchedProfile(id=row.id, profile_url=row.profile_url, name=row.name, last_post_url=row.last_post_url, last_post_id=row.last_post_id) for row in rows])


async def take_results(session: AsyncSession, rep_id: uuid.UUID, body: WatchResults, now: datetime) -> WatchResultsTaken:
    """One profile's read. Every post goes in the store once. A profile's first read, and anything it commented on before it was added, is a baseline: store and digest only."""
    if await watchlist.reader_id(session) != rep_id:
        raise Forbidden("This Watchtower isn't the one that reads the watch list.")
    profile = await session.get(_p, body.profile_id) if body.profile_id else None
    if profile is None and body.profile_url:
        profile = await session.scalar(select(_p).where(_p.slug == watchlist.normalized(body.profile_url)[0]))
    if profile is None:
        raise NotFound("That profile isn't on the watch list.")
    checked = body.checked_at.replace(tzinfo=None) if body.checked_at else now
    profile.last_checked_at, profile.last_status = checked, (body.status or "ok")[:500]
    first_read = profile.last_post_url is None and profile.last_post_id is None
    new_posts = engagements = 0
    for seen in body.posts:
        post, created = await store_post(
            session, post_url=seen.post_url, post_id=seen.post_id, author_name=seen.post_author_name, author_url=seen.post_author_url, author_headline=seen.post_author_headline,
            author_company=seen.post_author_company, text=seen.post_text_snippet, post_age=seen.post_age, now=now,
        )  # fmt: skip
        new_posts += created
        age = age_of(seen.comment_age)
        engaged_at = checked - age if age is not None else checked
        engagements += await add_engagement(
            session, post, who_name=profile.name, who_url=profile.profile_url, who_company=profile.company, kind=ENGAGED_AS[profile.type], comment=seen.competitor_comment_snippet,
            source=WATCH, now=now, profile_id=profile.id, baseline=first_read or engaged_at < profile.baseline_at, comment_age=seen.comment_age,
        )  # fmt: skip
    if body.posts:
        newest = body.posts[0]
        profile.last_post_url, profile.last_post_id = newest.post_url or profile.last_post_url, post_id_of(newest.post_url, newest.post_id) or profile.last_post_id
    profile.updated_at = now
    await session.commit()
    return WatchResultsTaken(posts=len(body.posts), new_posts=new_posts, engagements=engagements)


async def from_signado(session: AsyncSession, fields: dict[str, Any], signal_id: uuid.UUID, now: datetime) -> None:
    """A Signado lead with a post goes in the same store: the post, and the lead's engagement on it (47.1)."""
    post_url = fields.get("post_url")
    if not post_url:
        return
    engagement = str(fields.get("engagement") or fields.get("monitor") or "").lower()
    by_lead = "post" in engagement and "comment" not in engagement and "react" not in engagement
    post, _ = await store_post(
        session, post_url=str(post_url), post_id=None, author_name=fields.get("person") if by_lead else fields.get("author"),
        author_url=fields.get("person_url") if by_lead else fields.get("author_url"), author_headline=fields.get("title") if by_lead else None,
        author_company=fields.get("company") if by_lead else fields.get("author_company"), text=fields.get("text"), post_age=None, now=now,
    )  # fmt: skip
    await add_engagement(
        session, post, who_name=fields.get("person"), who_url=fields.get("person_url"), who_company=fields.get("company"), kind=SIGNADO,
        comment=None, source=SIGNADO, now=now, signal_id=signal_id,
    )  # fmt: skip
