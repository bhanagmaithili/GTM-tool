"""Who gets a full check tonight (spec 15.4), and starting one now when someone asks.

Each run is one Studio execution over up to ``batch_items`` accounts. The tick starts queued runs and polls them, as it
does for research.
"""
from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intent.models import IntentWatchRecord
from gtm.modules.intent.vocabulary import DEFAULT_INTENT, SCHEDULED_SEGMENTS, SEGMENT_ORDER, SLOTS, TRIGGER_FRESH_DAYS
from gtm.modules.sourcing.models import SourcingSettingsRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform.clock import zone_for
from gtm.platform.errors import Conflict, Unprocessable

_w = IntentWatchRecord
_RUN_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
# A night's plan missed by more than this (the worker was down) waits for tomorrow, rather than checking in the working day.
_PLAN_WINDOW = timedelta(hours=4)


def settings_of(row: SourcingSettingsRecord) -> dict[str, Any]:
    return {**DEFAULT_INTENT, **(row.intent or {})}


async def _content_owner_choice(session: AsyncSession, value: Any) -> str | None:
    """Empty clears it. Otherwise it must be an active user who works in Marketing, since a Marketing task given to anyone else would not show in their My day."""
    if not value:
        return None
    from gtm.modules.intent.reply_tasks import in_marketing

    try:
        user_id = uuid.UUID(str(value))
    except ValueError:
        raise Unprocessable("That isn't a user.") from None
    if await in_marketing(session, user_id) is None:
        raise Unprocessable("The content reply owner must be an active user who works in Marketing.")
    return str(user_id)


async def save_settings(session: AsyncSession, actor_id: uuid.UUID, changes: dict[str, Any], now: datetime) -> None:
    if "run_time" in changes and not _RUN_TIME.fullmatch(str(changes["run_time"])):
        raise Unprocessable("Run time must look like 04:00.")
    if "timezone" in changes:
        try:
            ZoneInfo(str(changes["timezone"]))
        except (ZoneInfoNotFoundError, ValueError):
            raise Unprocessable(f"{changes['timezone']} isn't a time zone.") from None
    if "content_reply_owner_id" in changes:
        changes["content_reply_owner_id"] = await _content_owner_choice(session, changes["content_reply_owner_id"])
    row = await load_settings(session)
    row.intent = {**settings_of(row), **changes}
    row.updated_by_id, row.updated_at = actor_id, now
    await session.commit()


def triggered(row: IntentWatchRecord, now: datetime) -> bool:
    """Something happened, and not so long ago that it's stale: one never checked (its check keeps failing, or there's no room) stops counting after a week."""
    return bool(row.trigger_reason) and (row.triggered_at is None or row.triggered_at >= now - timedelta(days=TRIGGER_FRESH_DAYS))


def is_due(row: IntentWatchRecord, settings: dict[str, Any], now: datetime, local_weekday: int) -> bool:
    """A trigger ignores the gaps. Otherwise: active on its check days, then each segment every so many days, never sooner than the minimum gap."""
    if triggered(row, now):
        return True
    if row.segment not in SCHEDULED_SEGMENTS:
        return False
    if row.segment == "active" and local_weekday not in settings["active_weekdays"]:
        return False
    if row.last_checked_at is None:
        return True
    gap = settings["min_gap_active"] if row.segment == "active" else settings["min_gap_other"]
    every = {"active": gap, "hot": settings["hot_every_days"], "warm": settings["warm_every_days"], "longtail": settings["longtail_every_days"], "client": settings["client_every_days"]}[row.segment]
    return now - row.last_checked_at >= timedelta(days=max(gap, every))


def order_key(row: IntentWatchRecord, now: datetime) -> tuple[Any, ...]:
    """Active, then hot, warm, longtail and client, so a longtail or client check never takes an active or hot account's place.
    Within a segment, triggered first, then whoever has waited longest."""
    return (SEGMENT_ORDER.index(row.segment), 0 if triggered(row, now) else 1, row.last_checked_at or datetime.min, row.domain)


def queue_run(session: AsyncSession, slot: StudioJobSlotRecord, rows: list[IntentWatchRecord], mode: str, now: datetime, *, started_by: uuid.UUID | None = None) -> StudioRunRecord:
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=started_by, queued_at=now, counts={}, skipped=[], request={"mode": mode, "watch_ids": [str(row.id) for row in rows]})
    session.add(run)
    return run


async def _usable_slot(session: AsyncSession, workspace: str = "sales") -> StudioJobSlotRecord | None:
    slot = await session.get(StudioJobSlotRecord, SLOTS[workspace])
    return slot if slot is not None and slot.ready else None


async def plan_tonight(session: AsyncSession, settings: dict[str, Any], now: datetime, local_weekday: int, workspace: str = "sales") -> int:
    """Queue tonight's runs, up to the cap. What doesn't fit stays due for tomorrow. Partnerships has its own slot and cap, and only while switched on."""
    slot = await _usable_slot(session, workspace)
    if slot is None or (workspace == "partner" and not settings.get("partner_intent_enabled")):
        return 0
    rows = list((await session.scalars(select(_w).where(_w.queued_run_id.is_(None), _w.workspace == workspace))).all())
    cap = settings["partner_nightly_cap"] if workspace == "partner" else settings["nightly_cap"]
    due = sorted((row for row in rows if is_due(row, settings, now, local_weekday)), key=lambda row: order_key(row, now))[:cap]
    size = max(1, int(settings["batch_items"]))
    queued = 0
    for mode, chosen in (("event", [row for row in due if triggered(row, now)]), ("scan", [row for row in due if not triggered(row, now)])):
        for start in range(0, len(chosen), size):
            batch = chosen[start : start + size]
            run = queue_run(session, slot, batch, mode, now)
            await session.flush()
            for row in batch:
                row.queued_run_id = run.id
            queued += 1
    await session.commit()
    return queued


async def plan_if_due(session: AsyncSession, now: datetime, *, allowed: bool, sweep: Callable[[AsyncSession, datetime], Awaitable[int]]) -> int:
    """Once a night, in production or where switched on: sweep, then plan."""
    row = await session.scalar(select(SourcingSettingsRecord).where(SourcingSettingsRecord.id == 1).with_for_update(skip_locked=True))
    if row is None:
        await session.commit()
        return 0
    settings = settings_of(row)
    zone = zone_for(settings["timezone"])
    local = now.replace(tzinfo=timezone.utc).astimezone(zone)
    hour, minute = (int(part) for part in str(settings["run_time"]).split(":"))
    planned_at = datetime.combine(local.date(), time(hour, minute), tzinfo=zone)
    in_window = planned_at <= local < planned_at + _PLAN_WINDOW
    if not allowed or not settings["enabled"] or not in_window or settings.get("last_planned_on") == local.date().isoformat():
        await session.commit()
        return 0
    row.intent = {**settings, "last_planned_on": local.date().isoformat()}
    await session.commit()
    await sweep(session, now)
    planned = await plan_tonight(session, settings, now, local.weekday())
    return planned + await plan_tonight(session, settings, now, local.weekday(), "partner")


async def release_finished(session: AsyncSession, now: datetime) -> None:
    """A run that's over no longer holds its accounts, however it ended. One it didn't check (an error, or the run failed) counts a failed check."""
    held = (await session.execute(
        select(_w, StudioRunRecord.queued_at).join(StudioRunRecord, StudioRunRecord.id == _w.queued_run_id).where(StudioRunRecord.job_slot.in_(tuple(SLOTS.values())), StudioRunRecord.status.not_in(ACTIVE_RUN_STATES))
    )).all()  # fmt: skip
    for row, queued_at in held:
        if row.last_checked_at is None or (queued_at is not None and row.last_checked_at < queued_at):
            row.failed_checks, row.last_failed_at = (row.failed_checks or 0) + 1, now
        row.queued_run_id = None
    if held:
        await session.commit()


async def check_now(session: AsyncSession, actor_id: uuid.UUID, *, domain_value: str | None, company_id: uuid.UUID | None, company_name: str | None, deal_id: uuid.UUID | None, sourcing_account_id: uuid.UUID | None, now: datetime) -> StudioRunRecord:
    """The "Check intent now" button: one account, starting within a minute. Ignores the gaps and the cap."""
    domain = root_domain(domain_value)
    if not domain:
        raise Unprocessable("This account has no real domain to check.")
    row = await session.scalar(select(_w).where(_w.domain == domain).with_for_update())
    # A partner row goes to Partnerships' workflow. A person pressing the button is a check on purpose, so it works while the nightly switch is off (the marked first run).
    workspace = row.workspace if row is not None and row.workspace in SLOTS else "sales"
    slot = await _usable_slot(session, workspace)
    if slot is None:
        raise Conflict(f"The {SLOTS[workspace]} slot is switched off or has no webhook.")
    if row is not None and row.queued_run_id:
        raise Conflict("A check for this account is already going.")
    if row is None:
        # Not on the watchlist: this one check, and the next reconcile takes it off again.
        row = IntentWatchRecord(domain=domain, company_name=company_name or domain, company_id=company_id, deal_id=deal_id, sourcing_account_id=sourcing_account_id, segment="longtail", sweep_state={}, created_at=now, updated_at=now)
        session.add(row)
    row.trigger_reason, row.triggered_at = "manual", now
    await session.flush()
    run = queue_run(session, slot, [row], "event", now, started_by=actor_id)
    await session.flush()
    row.queued_run_id = run.id
    await session.commit()
    return run
