"""Settings → LinkedIn watch list (spec 47.8): who Watchtower reads, from whose LinkedIn, and every change to it.

At most 10 are active. Nothing is deleted: removing a profile archives it, and the posts it brought in stay.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_watch.models import ClassifyBatchRecord, EngageItemRecord, EngagementRecord, PostRecord, WatchEventRecord, WatchProfileRecord, WatchSettingsRecord
from gtm.modules.linkedin_watch.schemas import WatchEventView, WatchList, WatchProfileChange, WatchProfileIn, WatchProfileView
from gtm.modules.linkedin_watch.vocabulary import CLASSIFY_ATTEMPTS, MAX_ACTIVE, PROFILE_URL, READER_STALE_AFTER
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

_p = WatchProfileRecord
_SHOWN_EVENTS = 20
_SAID = {
    "add": "added {name}", "restore": "added {name} back", "edit": "edited {name}", "pause": "paused {name}", "resume": "resumed {name}", "archive": "removed {name}",
    "reader": "set the reader to {name}", "classify_on": "switched on sorting new posts with the agent", "classify_off": "switched off sorting new posts with the agent",
}  # fmt: skip


def normalized(url: str) -> tuple[str, str]:
    """A linkedin.com/in/<slug> address, as its lowercase slug and the one way it's written."""
    found = PROFILE_URL.search(url or "")
    if found is None:
        raise Unprocessable("That isn't a LinkedIn profile address. It should look like linkedin.com/in/their-name.")
    slug = found[1].strip().lower()
    return slug, f"https://www.linkedin.com/in/{slug}/"


async def settings_of(session: AsyncSession) -> WatchSettingsRecord:
    await session.execute(insert(WatchSettingsRecord).values(id=1).on_conflict_do_nothing(index_elements=["id"]))
    return await session.get(WatchSettingsRecord, 1, populate_existing=True)  # type: ignore[return-value]


async def reader_id(session: AsyncSession) -> uuid.UUID | None:
    return await session.scalar(select(WatchSettingsRecord.reader_id).where(WatchSettingsRecord.id == 1))


def _log(session: AsyncSession, action: str, actor_id: uuid.UUID, now: datetime, profile: WatchProfileRecord | None = None, **detail: Any) -> None:
    session.add(WatchEventRecord(profile_id=profile.id if profile else None, action=action, actor_id=actor_id, at=now, detail={"name": profile.name if profile else None, **detail}))


async def _active_count(session: AsyncSession, *, besides: uuid.UUID | None = None) -> int:
    query = select(func.count()).select_from(_p).where(_p.active.is_(True), _p.archived_at.is_(None))
    if besides is not None:
        query = query.where(_p.id != besides)
    return await session.scalar(query) or 0


async def _room_for_one_more(session: AsyncSession, *, besides: uuid.UUID | None = None) -> None:
    if await _active_count(session, besides=besides) >= MAX_ACTIVE:
        raise Conflict(f"{MAX_ACTIVE} profiles are active already, which is as many as Watchtower reads. Pause one first.")


async def _no_twin(session: AsyncSession, slug: str, *, besides: uuid.UUID | None = None) -> None:
    twin = await session.scalar(select(_p).where(_p.slug == slug, _p.id != besides) if besides else select(_p).where(_p.slug == slug))
    if twin is not None:
        raise Conflict(f"{twin.name} is on the list already{' (archived)' if twin.archived_at else ''}.")


async def add(session: AsyncSession, actor_id: uuid.UUID, body: WatchProfileIn, now: datetime) -> WatchProfileRecord:
    """A removed profile added again comes back as the same row, so the posts it found stay with it. Either way its first read is a baseline."""
    slug, url = normalized(body.profile_url)
    removed = await session.scalar(select(_p).where(_p.slug == slug, _p.archived_at.is_not(None)))
    if removed is None:
        await _no_twin(session, slug)
    if body.active:
        await _room_for_one_more(session)
    profile = removed or _p(slug=slug, profile_url=url, created_at=now, created_by_id=actor_id)
    profile.name, profile.type, profile.company, profile.notes = body.name.strip(), body.type, (body.company or "").strip() or None, (body.notes or "").strip() or None
    profile.active, profile.archived_at, profile.baseline_at, profile.last_post_url, profile.last_post_id, profile.updated_at = body.active, None, now, None, None, now
    session.add(profile)
    await session.flush()
    _log(session, "restore" if removed else "add", actor_id, now, profile)
    await session.commit()
    return profile


async def _profile(session: AsyncSession, profile_id: uuid.UUID) -> WatchProfileRecord:
    profile = await session.get(_p, profile_id)
    if profile is None or profile.archived_at is not None:
        raise NotFound("That profile isn't on the list.")
    return profile


async def edit(session: AsyncSession, actor_id: uuid.UUID, profile_id: uuid.UUID, change: WatchProfileChange, now: datetime) -> None:
    profile = await _profile(session, profile_id)
    sent = change.model_dump(exclude_unset=True)
    if "profile_url" in sent:
        slug, url = normalized(sent.pop("profile_url"))
        if slug != profile.slug:
            await _no_twin(session, slug, besides=profile.id)
            # Someone else entirely: their first read is a baseline again.
            profile.slug, profile.profile_url, profile.last_post_url, profile.last_post_id, profile.baseline_at = slug, url, None, None, now
    action = "edit"
    if "active" in sent and sent["active"] != profile.active:
        if sent["active"]:
            await _room_for_one_more(session, besides=profile.id)
            # A resumed profile's next read is a baseline: what it engaged on while paused isn't today's.
            profile.baseline_at, profile.last_post_url, profile.last_post_id = now, None, None
        action = "resume" if sent["active"] else "pause"
    for key in ("name", "type", "company", "notes", "active"):
        if key in sent:
            value = sent[key]
            setattr(profile, key, (value.strip() or None) if isinstance(value, str) and key in ("company", "notes") else value)
    profile.updated_at = now
    _log(session, action, actor_id, now, profile, fields=sorted(set(change.model_fields_set)))
    await session.commit()


async def archive(session: AsyncSession, actor_id: uuid.UUID, profile_id: uuid.UUID, now: datetime) -> None:
    """Off the list for good. The posts it found stay in the post store."""
    profile = await _profile(session, profile_id)
    profile.active, profile.archived_at, profile.updated_at = False, now, now
    _log(session, "archive", actor_id, now, profile)
    await session.commit()


async def set_classify(session: AsyncSession, actor_id: uuid.UUID, on: bool, now: datetime) -> None:
    row = await settings_of(session)
    if row.classify_on != on:
        row.classify_on, row.updated_by_id, row.updated_at = on, actor_id, now
        session.add(WatchEventRecord(action="classify_on" if on else "classify_off", actor_id=actor_id, at=now, detail={}))
    await session.commit()


async def set_reader(session: AsyncSession, actor_id: uuid.UUID, user_id: uuid.UUID, now: datetime) -> None:
    person = await session.get(UserRecord, user_id)
    if person is None or not person.is_active:
        raise Unprocessable("Pick someone on the team.")
    row = await settings_of(session)
    row.reader_id, row.updated_by_id, row.updated_at = person.id, actor_id, now
    session.add(WatchEventRecord(action="reader", actor_id=actor_id, at=now, detail={"name": person.name}))
    await session.commit()


async def view(session: AsyncSession, now: datetime) -> WatchList:
    profiles = (await session.scalars(select(_p).order_by(_p.archived_at.is_not(None), _p.active.desc(), func.lower(_p.name)))).all()
    found = dict((await session.execute(
        select(EngagementRecord.watch_profile_id, func.count(func.distinct(EngagementRecord.post_ref))).where(EngagementRecord.seen_at >= now - timedelta(days=7), EngagementRecord.watch_profile_id.is_not(None))
        .group_by(EngagementRecord.watch_profile_id)
    )).tuples().all())  # fmt: skip
    events = (await session.scalars(select(WatchEventRecord).order_by(WatchEventRecord.at.desc()).limit(_SHOWN_EVENTS))).all()
    reader = await reader_id(session)
    people = {row.id: row.name for row in (await session.execute(
        select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({p.created_by_id for p in profiles} | {e.actor_id for e in events} | {reader}))
    )).all()}  # fmt: skip
    last_report = max((p.last_checked_at for p in profiles if p.last_checked_at), default=None)
    named = {p.id: p.name for p in profiles}
    unsorted = and_(PostRecord.classified_at.is_(None), PostRecord.archived_at.is_(None))
    waiting = await session.scalar(select(func.count()).select_from(PostRecord).where(unsorted)) or 0
    stuck = await session.scalar(select(func.count()).select_from(PostRecord).where(unsorted, PostRecord.classify_attempts >= CLASSIFY_ATTEMPTS)) or 0
    last_error = await session.scalar(select(ClassifyBatchRecord.error).where(ClassifyBatchRecord.status.in_(("failed", "expired"))).order_by(ClassifyBatchRecord.sent_at.desc()).limit(1))
    on = bool((await settings_of(session)).classify_on)
    test_posts = await session.scalar(select(func.count()).select_from(PostRecord).where(PostRecord.is_test.is_(True), PostRecord.archived_at.is_(None))) or 0
    test_items = await session.scalar(select(func.count()).select_from(EngageItemRecord).where(EngageItemRecord.is_test.is_(True), EngageItemRecord.closed_at.is_(None))) or 0
    return WatchList(
        profiles=[
            WatchProfileView(
                id=p.id, name=p.name, profile_url=p.profile_url, type=p.type, company=p.company, notes=p.notes, active=p.active and p.archived_at is None, archived=p.archived_at is not None,  # type: ignore[arg-type]
                last_checked_at=p.last_checked_at, last_status=p.last_status, posts_7d=found.get(p.id, 0), created_at=p.created_at,
                created_by=PersonRef(id=p.created_by_id, name=people.get(p.created_by_id, "Former user")) if p.created_by_id else None,
            )
            for p in profiles
        ],
        active=sum(1 for p in profiles if p.active and p.archived_at is None), max_active=MAX_ACTIVE,
        reader=PersonRef(id=reader, name=people.get(reader, "Former user")) if reader else None, reader_last_report_at=last_report,
        reader_stale=reader is not None and (last_report is None or now - last_report > READER_STALE_AFTER),
        classify_on=on, posts_waiting=waiting, posts_stuck=stuck, classify_error=last_error, test_posts=test_posts, test_items=test_items,
        history=[WatchEventView(at=e.at, who=people.get(e.actor_id, "Someone") if e.actor_id else "Someone", said=_SAID.get(e.action, e.action).format(name=(e.detail or {}).get("name") or named.get(e.profile_id) or "a profile")) for e in events],
    )  # fmt: skip
