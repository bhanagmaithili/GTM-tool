"""From a sorted post to the people who should see it (spec 47.3).

A post goes to its account's AE and SDR in Engage on LinkedIn, or to the SDR alone, or to Rakesh's Thought leadership list, or only to the
weekly digest. A post whose only engagements are a profile's first read is for the store and the digest: it never makes an item. A company
using a competitor's product is a positive high-intent signal on its account, and nothing here ever lowers an account's intent (spec 47.2).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch.models import EngageItemRecord, EngagementRecord, PostRecord
from gtm.modules.linkedin_watch.vocabulary import COMPETITOR_KINDS, LIST_ZONE, RAKESH_EMAIL
from gtm.modules.sourcing.names import root_domain
from gtm.modules.watchtower.matching import excluded_companies, load_watched, trigger_watch
from gtm.platform.clock import zone_for
from gtm.platform.identity import UserRecord

_BATCH = 200
_ACCOUNT_ROUTES = ("account_owner", "ae_sdr", "sdr_only")


def list_expiry(now: datetime) -> datetime:
    """The end of the day after today, Rakesh's time: an item is on his list today and tomorrow, then it expires."""
    zone = zone_for(LIST_ZONE)
    local = now.replace(tzinfo=timezone.utc).astimezone(zone)
    return datetime.combine(local.date() + timedelta(days=2), datetime.min.time(), tzinfo=zone).astimezone(timezone.utc).replace(tzinfo=None)


async def _signal(session: AsyncSession, post: PostRecord, account: AccountRecord, now: datetime, *, strength: str) -> bool:
    """One positive signal on the account, once per post. A competitor customer is this too: they have the pain and the budget."""
    key = f"post:{post.id}"
    if await session.scalar(select(IntentSignalRecord.id).where(IntentSignalRecord.signal_key == key).limit(1)):
        return False
    session.add(IntentSignalRecord(
        id=uuid.uuid4(), domain=root_domain(account.domain), source="linkedin_post", polarity="positive", type="uses_competitor" if post.competitor_customer else "linkedin_post",
        detail=post.why or post.text_snippet, date=now.date().isoformat(), source_url=post.post_url, strength=strength, is_trigger=False, company_id=account.id, ae_user_id=account.assigned_to_id,
        signal_key=key, person=post.author_name, person_url=post.author_url, headline=post.author_headline, company_name=account.name, captured_at=now,
        extra={"post_id": str(post.id), "sub_type": post.sub_type, "competitor_present": post.competitor_present, "competitor_customer": post.competitor_customer},
    ))  # fmt: skip
    watched = await load_watched(session)
    watch = watched.of_company(account.id, root_domain(account.domain))
    if watch is not None and strength == "strong" and watch.segment != "client":
        trigger_watch(watch, "linkedin_post", now)
    return True


async def _item(session: AsyncSession, post: PostRecord, *, route: str, company_id: uuid.UUID | None, user_id: uuid.UUID | None, deal_risk: bool, now: datetime) -> int:
    values = dict(
        id=uuid.uuid4(), post_ref=post.id, company_id=company_id, user_id=user_id, route=route, kind="post", category=post.category, sub_type=post.sub_type,
        high_intent=post.category == "high_intent", deal_risk=deal_risk, priority=post.priority or 3, why=post.why, engage_angle=post.engage_angle, person_name=post.author_name,
        person_url=post.author_url, created_at=now, expires_at=list_expiry(now) if route == "rakesh" else None, is_test=post.is_test,
    )  # fmt: skip
    done = await session.execute(insert(EngageItemRecord).values(**values).on_conflict_do_nothing())
    return done.rowcount or 0


async def route_post(session: AsyncSession, post: PostRecord, now: datetime, *, rakesh: uuid.UUID | None) -> int:
    """The items this post makes. Returns how many."""
    engagements = (await session.scalars(select(EngagementRecord).where(EngagementRecord.post_ref == post.id))).all()
    live = [row for row in engagements if not row.baseline]
    if not live or post.route in (None, "ignore", "intel_digest", "sourcing"):
        return 0
    account = await session.get(AccountRecord, post.crm_company_id) if post.crm_company_id else None
    if account is not None and await excluded_companies(session, {account.id}):
        return 0
    made = 0
    # Only a watched competitor's comment can make deal risk: an influencer's never does (47.8).
    risk = post.sub_type == "competitor_engagement" and any(row.kind in COMPETITOR_KINDS for row in live)
    if account is not None and not post.is_test and (post.category == "high_intent" or post.competitor_customer):
        await _signal(session, post, account, now, strength="strong" if post.category == "high_intent" else "medium")
    if post.route in _ACCOUNT_ROUTES and account is not None:
        made += await _item(session, post, route=post.route, company_id=account.id, user_id=None, deal_risk=risk, now=now)
    elif post.route == "rakesh" and rakesh is not None:
        made += await _item(session, post, route="rakesh", company_id=account.id if account else None, user_id=rakesh, deal_risk=False, now=now)
    return made


async def route_new(session: AsyncSession, now: datetime) -> dict[str, int]:
    """Every sorted post that hasn't been routed yet, once."""
    posts = (await session.scalars(select(PostRecord).where(PostRecord.classified_at.is_not(None), PostRecord.routed_at.is_(None), PostRecord.archived_at.is_(None)).order_by(PostRecord.classified_at).limit(_BATCH))).all()
    rakesh = await session.scalar(select(UserRecord.id).where(func.lower(UserRecord.email) == RAKESH_EMAIL, UserRecord.is_active.is_(True)))
    items = 0
    for post in posts:
        items += await route_post(session, post, now, rakesh=rakesh)
        post.routed_at = now
    return {"routed": len(posts), "items": items}
