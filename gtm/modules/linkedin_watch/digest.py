"""The weekly Market intel digest (spec 47.3): what competitors posted and engaged with, their events and communities, and who uses one.

It goes to Rakesh and Raghav on Monday morning by the notification rule, and is built from the post store, so a profile's first read counts here
even though it makes no items. Test posts never go in a real digest, and a test digest is made only from test posts and goes to one person.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_watch.models import DigestRecord, EngagementRecord, PostRecord, WatchProfileRecord
from gtm.modules.linkedin_watch.vocabulary import DIGEST_EVENT, DIGEST_HOUR, DIGEST_WEEKDAY, LIST_ZONE
from gtm.modules.notifications import service
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.events import crm_url
from gtm.modules.notifications.models import NotificationRuleRecord
from gtm.platform.clock import zone_for

_SHOWN = 10
_EVENTISH = ("event", "communit", "meetup", "webinar", "conference", "summit")


def _short(text: str | None, limit: int = 140) -> str:
    one = " ".join((text or "").split())
    return one if len(one) <= limit else one[: limit - 1] + "…"


def _local(now: datetime) -> datetime:
    return now.replace(tzinfo=timezone.utc).astimezone(zone_for(LIST_ZONE))


def week_start(now: datetime) -> date:
    local = _local(now)
    return (local - timedelta(days=(local.weekday() - DIGEST_WEEKDAY) % 7)).date()


async def build(session: AsyncSession, since: datetime, *, test: bool) -> tuple[str, dict[str, int]]:
    posts = (await session.scalars(select(PostRecord).where(PostRecord.first_seen_at >= since, PostRecord.is_test.is_(test), PostRecord.archived_at.is_(None)).order_by(PostRecord.priority.asc().nulls_last(), PostRecord.first_seen_at.desc()))).all()
    ids = {post.id for post in posts}
    rows = (await session.execute(
        select(WatchProfileRecord.name, WatchProfileRecord.company, func.count(), func.count(func.distinct(EngagementRecord.post_ref)))
        .join(EngagementRecord, EngagementRecord.watch_profile_id == WatchProfileRecord.id).where(WatchProfileRecord.type == "competitor", EngagementRecord.post_ref.in_(ids))
        .group_by(WatchProfileRecord.name, WatchProfileRecord.company).order_by(func.count().desc())
    )).all() if ids else []  # fmt: skip
    own = [post for post in posts if post.category == "market_intel" or post.route == "intel_digest"]
    events = [post for post in posts if any(word in f"{post.sub_type} {post.text_snippet}".lower() for word in _EVENTISH) and post.category in ("market_intel", "ignore", None)]
    customers = [post for post in posts if post.competitor_customer]
    lines = ["Competitors this week"]
    lines += [f"- {name} ({company or 'competitor'}): {count} comment{'s' if count != 1 else ''} on {distinct} post{'s' if distinct != 1 else ''}" for name, company, count, distinct in rows] or ["- Nothing new."]
    lines += ["", "Their own posts and narratives"]
    lines += [f"- {post.author_name or 'Someone'}: {_short(post.text_snippet)}{f' ({_short(post.why, 100)})' if post.why else ''}" for post in own[:_SHOWN]] or ["- Nothing new."]
    lines += ["", "Events and communities"]
    lines += [f"- {post.author_name or 'Someone'}: {_short(post.text_snippet)}" for post in events[:_SHOWN]] or ["- Nothing new."]
    lines += ["", "Accounts using a competitor"]
    lines += [f"- {post.author_company or post.author_name or 'Someone'}: {_short(post.why or post.text_snippet)}" for post in customers[:_SHOWN]] or ["- None this week."]
    return "\n".join(lines), {"posts": len(posts), "competitor_profiles": len(rows), "narratives": len(own), "events": len(events), "customers": len(customers)}


async def due(session: AsyncSession, now: datetime) -> bool:
    """Monday from 08:00, Rakesh's time, until midnight, and once a week. A Monday the tick missed isn't made up for on Tuesday."""
    local = _local(now)
    if local.weekday() != DIGEST_WEEKDAY or local.hour < DIGEST_HOUR:
        return False
    sent = await session.scalar(select(DigestRecord.id).where(DigestRecord.week_start == week_start(now), DigestRecord.is_test.is_(False)).limit(1))
    return sent is None


async def send(session: AsyncSession, now: datetime, *, test_email: str | None = None) -> int:
    """Build the digest and hand it to the notification rule. A test goes only to the person who asked.

    A week with nothing in it is recorded as the week's digest but not sent, so nobody gets four "Nothing new." lines."""
    test = test_email is not None
    body, counts = await build(session, now - timedelta(days=7), test=test)
    rule = await session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.event == DIGEST_EVENT, NotificationRuleRecord.enabled.is_(True)).limit(1))
    empty = not any(counts[key] for key in ("competitor_profiles", "narratives", "events", "customers"))
    queued = 0
    if rule is not None and (test or not empty):
        week = week_start(now)
        details = {"tokens": {"week": f"{week:%-d %b}", "digest": body, "url": crm_url("/my-day")}, "dedupe": f"market-intel:{week}"}
        settings = await notification_settings.load(session)
        queued = service.queue(session, rule, details, settings, now, status="pending", key=None, test_email=test_email) if test else await service.fire(session, rule, details, settings, now)
    session.add(DigestRecord(week_start=week_start(now), sent_at=now, is_test=test, counts={**counts, "queued": queued}, body=body))
    return queued
