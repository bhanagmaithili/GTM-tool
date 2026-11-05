"""Who each AE's extension saves to Sales Navigator (spec 14.1 and 14.2), at a human pace and no more than the cap."""
from __future__ import annotations

import uuid
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.intent.models import IntentSignalRecord, IntentWatchRecord
from gtm.modules.intent.people import KeyPerson, key_people
from gtm.modules.intent.schedule import settings_of as intent_settings_of
from gtm.modules.intent.vocabulary import MQL_STAGE
from gtm.modules.linkedin_send import diag
from gtm.modules.sourcing.models import SourcingSettingsRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.watchtower.config import cap_for, settings_of
from gtm.modules.watchtower.matching import clip
from gtm.modules.watchtower.models import SalesNavPersonRecord, SalesNavQueueRecord
from gtm.modules.watchtower.schemas import FillResult, QueueItem
from gtm.modules.watchtower.vocabulary import COUNTED_SAVES, MAX_ATTEMPTS, QUEUE_SEGMENTS, RETRY_AFTER_DAYS, RETRYABLE, UNMATCHED_KEEP_DAYS
from gtm.platform import workspace
from gtm.platform.clock import zone_for
from gtm.platform.errors import NotFound
from gtm.platform.identity import UserRecord

_q = SalesNavQueueRecord
_FILL_WINDOW = timedelta(hours=4)


async def fill(session: AsyncSession, now: datetime) -> FillResult:
    """Bring each AE's list in step with the accounts they own. People already saved stay saved, and are never queued again."""
    result = FillResult()
    if not settings_of(await load_settings(session))["enabled"]:
        await session.commit()
        return result
    # Only reps whose Watchtower has reported a Sales Navigator page, and who aren't switched off (spec 48.7).
    syncing = set((await session.scalars(select(SalesNavPersonRecord.user_id).where(SalesNavPersonRecord.enabled.is_(True), SalesNavPersonRecord.salesnav_seen_at.is_not(None)))).all())
    syncing -= await workspace.partnerships_team(session)  # Sales reps only for now (Rakesh 4 Nov).
    active_users = set((await session.scalars(select(UserRecord.id).where(UserRecord.is_active.is_(True)))).all())
    watches = list((await session.scalars(select(IntentWatchRecord).where(IntentWatchRecord.segment.in_(QUEUE_SEGMENTS), IntentWatchRecord.company_id.is_not(None)))).all())
    deal_ids = {watch.deal_id for watch in watches if watch.deal_id}
    deals = {deal.id: deal for deal in (await session.execute(select(DealRecord.id, DealRecord.assigned_to_id, DealRecord.stage, DealRecord.mql_qualified_at).where(DealRecord.id.in_(deal_ids)))).all()} if deal_ids else {}
    company_ids = {watch.company_id for watch in watches}
    account_owners = dict((await session.execute(select(AccountRecord.id, AccountRecord.assigned_to_id).where(AccountRecord.id.in_(company_ids)))).tuples().all()) if company_ids else {}
    people = await key_people(session, company_ids) if company_ids else {}
    planned: dict[tuple[uuid.UUID, uuid.UUID], tuple[IntentWatchRecord, KeyPerson]] = {}
    for watch in watches:
        deal = deals.get(watch.deal_id) if watch.deal_id else None
        # An MQL counts once it has passed the M1-M4 check.
        if deal is not None and deal.stage == MQL_STAGE and deal.mql_qualified_at is None:
            continue
        owner = (deal.assigned_to_id if deal else None) or account_owners.get(watch.company_id)
        if owner is None or owner not in active_users or owner not in syncing:
            continue
        for person in people.get(watch.company_id, []):
            planned[(owner, person.id)] = (watch, person)
    rows = {(row.ae_user_id, row.contact_id): row for row in (await session.scalars(select(_q))).all()}
    retry_before = now - timedelta(days=RETRY_AFTER_DAYS)
    for key, (watch, person) in planned.items():
        row = rows.get(key)
        if row is None:
            url = person.linkedin_url
            session.add(SalesNavQueueRecord(
                ae_user_id=key[0], contact_id=person.id, account_company_id=watch.company_id, deal_id=watch.deal_id, segment=watch.segment, name=person.name, company=watch.company_name, linkedin_url=url,
                salesnav_url=url if "/sales/lead/" in url.lower() else None, status="pending", attempts=0, created_at=now,
            ))  # fmt: skip
            result.queued += 1
        elif row.status in RETRYABLE and row.attempts < MAX_ATTEMPTS and row.last_attempt_at is not None and row.last_attempt_at <= retry_before:
            row.status = "pending"
            result.retried += 1
    # Someone who's no longer a key person for this AE (the account moved, or dropped out of the segments) isn't saved after all.
    for key, row in rows.items():
        if row.status == "pending" and key not in planned:
            await session.delete(row)
            result.removed += 1
    await session.commit()
    return result


async def saves_today(session: AsyncSession, user_id: uuid.UUID, now: datetime) -> int:
    """Over the last 24 hours rather than since midnight, so no time zone's midnight lets through two days' saves at once."""
    return await session.scalar(select(func.count()).select_from(_q).where(_q.ae_user_id == user_id, _q.status.in_(COUNTED_SAVES), _q.last_attempt_at > now - timedelta(hours=24))) or 0


async def next_items(session: AsyncSession, user_id: uuid.UUID, limit: int | None, now: datetime) -> list[QueueItem]:
    """Their pending people, oldest first. Nothing at all until saves are switched on for them, and never over the cap."""
    settings = settings_of(await load_settings(session))
    person = await session.get(SalesNavPersonRecord, user_id)
    if not settings["enabled"] or person is None or not person.enabled or not person.saves_enabled:
        return []
    room = cap_for(settings, person) - await saves_today(session, user_id, now)
    if room <= 0:
        return []
    rows = (await session.scalars(select(_q).where(_q.ae_user_id == user_id, _q.status == "pending").order_by(_q.created_at, _q.id).limit(min(limit, room) if limit else room))).all()
    return [QueueItem(queue_id=row.id, name=row.name, company=row.company, linkedin_url=row.linkedin_url, salesnav_url=row.salesnav_url) for row in rows]


async def acknowledge(session: AsyncSession, user_id: uuid.UUID, queue_id: uuid.UUID, status: str, detail: str | None, now: datetime) -> None:
    row = await session.get(_q, queue_id)
    if row is None or row.ae_user_id != user_id:
        raise NotFound("That isn't on your list.")
    row.status, row.detail, row.attempts, row.last_attempt_at = status, clip(detail, 2000), row.attempts + 1, now
    await session.commit()


async def purge_unmatched(session: AsyncSession, now: datetime) -> int:
    """Unmatched signals are kept for 30 days, whether or not someone dismissed them."""
    cutoff = now - timedelta(days=UNMATCHED_KEEP_DAYS)
    old = (await session.scalars(select(IntentSignalRecord).where(IntentSignalRecord.source == "salesnav", IntentSignalRecord.domain.is_(None), IntentSignalRecord.triage.is_not(None), IntentSignalRecord.created_at < cutoff))).all()
    for signal in old:
        await session.delete(signal)
    await session.commit()
    return len(old)


async def nightly_if_due(session: AsyncSession, now: datetime) -> FillResult | None:
    """Once a night, at the time intent tracking plans: refill the lists and clear out old unmatched signals."""
    row: SourcingSettingsRecord | None = await session.scalar(select(SourcingSettingsRecord).where(SourcingSettingsRecord.id == 1).with_for_update(skip_locked=True))
    if row is None:
        await session.commit()
        return None
    intent = intent_settings_of(row)
    zone = zone_for(intent["timezone"])
    local = now.replace(tzinfo=timezone.utc).astimezone(zone)
    hour, minute = (int(part) for part in str(intent["run_time"]).split(":"))
    planned_at = datetime.combine(local.date(), time(hour, minute), tzinfo=zone)
    if not planned_at <= local < planned_at + _FILL_WINDOW or settings_of(row).get("last_filled_on") == local.date().isoformat():
        await session.commit()
        return None
    row.salesnav = {**settings_of(row), "last_filled_on": local.date().isoformat()}
    await session.commit()
    await purge_unmatched(session, now)
    await diag.purge(session, now)
    return await fill(session, now)
