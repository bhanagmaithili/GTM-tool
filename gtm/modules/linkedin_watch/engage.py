"""Engage items in My day (spec 47.3 and 47.6), and closing them by Watchtower's engage checks (handoff 21:45, 22:30).

An item is for its account's AE and SDR as they are when it's shown (the SDR alone for an sdr_only one), or for one person's own list.
Deal risk first, then high intent, then warm-ups. One confirmed engagement, by anyone it was for, closes it for all of them. A Sales
Navigator item is one person's own, so each rep closes theirs (spec 48.6); it has its signal where a post item has its post.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch.models import EngageItemRecord, EngagementRecord, PostRecord, WatchProfileRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.linkedin_watch.schemas import EngageAck, EngageCheck, EngageChecks, EngagedBy, EngageList, EngageResult, EngageRow
from gtm.modules.linkedin_watch.vocabulary import COMPETITOR_KINDS, PROFILE_URL, SLACK, THOUGHT_LEADERSHIP, THOUGHT_LEADERSHIP_SHOWN, age_of
from gtm.platform.errors import NotFound
from gtm.platform.schemas import PersonRef

_i, _a, _s = EngageItemRecord, AccountRecord, IntentSignalRecord
# A post item is confirmed by a comment on it. LinkedIn shows a post under two ids, so a comment on the same author's post counts when it's newer than the item.
_POST_MATCHES, _FALLBACK = ("post_id",), ("author_fallback", "author")


def _for(user_id: uuid.UUID, now: datetime, *, show_test: bool = False):
    """Open items for this person: their own list, or their accounts' as AE or SDR."""
    owned = select(_a.id).where(or_(_a.assigned_to_id == user_id, _a.sdr_id == user_id))
    as_sdr = select(_a.id).where(_a.sdr_id == user_id)
    theirs = or_(
        _i.user_id == user_id,
        and_(_i.user_id.is_(None), _i.route != "sdr_only", _i.company_id.in_(owned)),
        and_(_i.user_id.is_(None), _i.route == "sdr_only", _i.company_id.in_(as_sdr)),
    )
    open_now = and_(_i.closed_at.is_(None), or_(_i.expires_at.is_(None), _i.expires_at > now))
    return and_(theirs, open_now) if show_test else and_(theirs, open_now, _i.is_test.is_(False))


class _Competitors:
    """Who's an active competitor on the watch list: their profiles, and their companies. Only a post by one of them is "a competitor's" (5 Nov 2026)."""

    def __init__(self, profiles: list[WatchProfileRecord]) -> None:
        self.slugs = {profile.slug.lower() for profile in profiles if profile.slug}
        self.companies = {profile.company.strip().lower() for profile in profiles if (profile.company or "").strip()}

    def wrote(self, url: str | None, company: str | None) -> bool:
        found = PROFILE_URL.search(url or "")
        return bool(found and found[1].lower() in self.slugs) or (company or "").strip().lower() in self.companies


async def _competitors(session: AsyncSession) -> _Competitors:
    return _Competitors(list((await session.scalars(select(WatchProfileRecord).where(WatchProfileRecord.type == "competitor", WatchProfileRecord.active.is_(True), WatchProfileRecord.archived_at.is_(None)))).all()))


def _order():
    return (_i.deal_risk.desc(), _i.high_intent.desc(), _i.priority.asc(), _i.created_at.desc())


async def mine(session: AsyncSession, user_id: uuid.UUID, now: datetime, *, show_test: bool = False) -> EngageList:
    rows = (await session.execute(
        select(_i, PostRecord, _a.name, _s.source_url, ProspectRecord.linkedin_url).outerjoin(PostRecord, PostRecord.id == _i.post_ref).outerjoin(_s, _s.id == _i.signal_ref).outerjoin(_a, _a.id == _i.company_id)
        .outerjoin(ProspectRecord, ProspectRecord.id == _s.contact_id)
        .where(_for(user_id, now, show_test=show_test)).order_by(*_order())
    )).all()  # fmt: skip
    engaged: dict[uuid.UUID, list[EngagedBy]] = {}
    posts = {post.id for _, post, _, _, _ in rows if post is not None}
    if posts:
        for row in (await session.scalars(select(EngagementRecord).where(EngagementRecord.post_ref.in_(posts)).order_by(EngagementRecord.seen_at))).all():
            # The competitor's comment is what gives the rep the context (47.3).
            engaged.setdefault(row.post_ref, []).append(EngagedBy(name=row.who_name, company=row.who_company, kind=row.kind, comment=row.comment_snippet))

    competitors = await _competitors(session)
    # The prospect the alert is about, when the signal didn't name one: the person of that name at that account.
    names = {(item.company_id, (item.person_name or "").strip().lower()) for item, *_ in rows if item.person_name and item.company_id}
    by_name: dict[tuple[uuid.UUID, str], str] = {}
    if names:
        for company, first, last, url in (await session.execute(select(ProspectRecord.company_id, ProspectRecord.first_name, ProspectRecord.last_name, ProspectRecord.linkedin_url).where(ProspectRecord.company_id.in_({one[0] for one in names}), ProspectRecord.linkedin_url.is_not(None)))).all():
            by_name.setdefault((company, f"{first or ''} {last or ''}".strip().lower()), url)

    def row_of(item: EngageItemRecord, post: PostRecord | None, account: str | None, signal_url: str | None, contact_url: str | None) -> EngageRow:
        row = _row(item, post, account, engaged.get(post.id, []) if post is not None else [], signal_url)
        row.profile_url = _public(PROFILE, item.person_url, post.author_url if post is not None else None, contact_url, by_name.get((item.company_id, (item.person_name or "").strip().lower())))
        if row.profile_url is None and (found := _public(PROFILE, item.found_profile_url)):
            row.profile_url, row.profile_found = found, True
        row.company_page_url = _public(COMPANY, item.person_url)
        row.competitor_post = competitors.wrote(post.author_url, post.author_company) if post is not None else competitors.wrote(item.person_url, None)
        return row

    shown = [row_of(*row) for row in rows if row[0].route != THOUGHT_LEADERSHIP]
    # Rakesh's list: a competitor in the comments first, then priority, then newest. At most 15 at a time (47.3).
    own = sorted((row for row in rows if row[0].route == THOUGHT_LEADERSHIP), key=lambda row: (not (row[1] and row[1].competitor_present), row[0].priority, -row[0].created_at.timestamp()))
    hidden = 0 if show_test else await session.scalar(select(func.count()).select_from(_i).where(_for(user_id, now, show_test=True), _i.is_test.is_(True))) or 0
    return EngageList(test_items=hidden, engage=shown, thought_leadership=[row_of(*row) for row in own[:THOUGHT_LEADERSHIP_SHOWN]])


# What a rep without Sales Navigator can open: a person's own LinkedIn page, or a company's. A Sales Navigator address (linkedin.com/sales/...) is neither.
PROFILE = re.compile(r"^https?://([a-z]+\.)?linkedin\.com/in/[^/?#\s]+", re.IGNORECASE)
COMPANY = re.compile(r"^https?://([a-z]+\.)?linkedin\.com/company/[^/?#\s]+", re.IGNORECASE)


def _public(pattern: re.Pattern[str], *urls: str | None) -> str | None:
    return next((url.strip() for url in urls if url and pattern.match(url.strip())), None)


def _row(item: EngageItemRecord, post: PostRecord | None, account: str | None, engaged: list[EngagedBy], signal_url: str | None = None) -> EngageRow:
    """A Sales Navigator item has no post of ours: its link is the one Sales Navigator gave, and its words are in why."""
    competitors_first = sorted(engaged, key=lambda one: one.kind not in COMPETITOR_KINDS)
    return EngageRow(
        id=item.id, kind=item.kind, route=item.route, high_intent=item.high_intent, deal_risk=item.deal_risk, priority=item.priority,  # type: ignore[arg-type]
        account=PersonRef(id=item.company_id, name=account) if item.company_id and account else None, person_name=item.person_name, person_url=item.person_url,
        post_url=post.post_url if post else signal_url, post_author=post.author_name if post else item.person_name, post_text=post.text_snippet if post else None,
        why=item.why, engage_angle=item.engage_angle, engaged_by=competitors_first, created_at=item.created_at,
    )  # fmt: skip


def _close(item: EngageItemRecord, how: str, by: uuid.UUID, now: datetime, evidence: dict[str, Any] | None = None) -> None:
    item.closed_at, item.closed_how, item.closed_by_id, item.evidence = now, how, by, evidence


async def done_by_hand(session: AsyncSession, user_id: uuid.UUID, item_id: uuid.UUID, now: datetime) -> None:
    """The rep says they've engaged. It closes for everyone it was for."""
    item = await session.scalar(select(_i).where(_i.id == item_id, _for(user_id, now, show_test=True)))
    if item is None:
        raise NotFound("That isn't on your list any more.")
    _close(item, "by_hand", user_id, now)
    await session.commit()


async def checks_for(session: AsyncSession, rep_id: uuid.UUID, now: datetime) -> EngageChecks:
    """What Watchtower should look for in this rep's own recent activity."""
    url = func.coalesce(PostRecord.post_url, _s.source_url)
    rows = (await session.execute(select(_i, url).outerjoin(PostRecord, PostRecord.id == _i.post_ref).outerjoin(_s, _s.id == _i.signal_ref).where(_for(rep_id, now), _i.kind != "account").order_by(_i.created_at))).all()
    # An account item has nothing of the rep's for Watchtower to find: it's closed by hand.
    return EngageChecks(items=[EngageCheck(id=item.id, kind=item.kind, post_url=url, person_url=item.person_url, created_at=item.created_at) for item, url in rows])  # type: ignore[arg-type]


def confirms(item: EngageItemRecord, result: EngageResult, now: datetime) -> str | None:
    """Whether what Watchtower found closes the item, and as what. Ages are LinkedIn's "3d", so there's a day of slack."""
    evidence = result.evidence
    if not result.found or evidence is None or evidence.type is None:
        return None
    checked = result.checked_at.replace(tzinfo=None) if result.checked_at else now
    age = age_of(evidence.age)
    after_item = age is None or checked - age >= item.created_at - SLACK
    if item.kind == "post":
        if evidence.type != "comment":
            return None
        return "commented" if evidence.match in _POST_MATCHES or (evidence.match in _FALLBACK and age is not None and after_item) else None
    # A profile item: any comment or reaction on their posts after it was made. Watchtower only reports reactions it first saw after its baseline.
    return ("commented" if evidence.type == "comment" else "reacted") if after_item else None


async def acknowledge(session: AsyncSession, rep_id: uuid.UUID, body: EngageAck, now: datetime) -> int:
    ids = {result.id for result in body.results}
    items = {item.id: item for item in (await session.scalars(select(_i).where(_i.id.in_(ids), _for(rep_id, now, show_test=True)))).all()} if ids else {}
    closed = 0
    for result in body.results:
        item = items.get(result.id)
        how = confirms(item, result, now) if item is not None else None
        if item is None or how is None:
            continue
        _close(item, how, rep_id, now, {**(result.evidence.model_dump() if result.evidence else {}), "checked_at": (result.checked_at or now).isoformat()})
        closed += 1
    await session.commit()
    return closed
