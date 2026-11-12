"""The kill switch, the limits and each rep's switch (spec 36.3 and 36.4). Kept apart from the queue, so the rule for a campaign's LinkedIn steps can ask without loading it."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, time, timedelta
from typing import Any
from urllib.parse import urlparse

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import versions
from gtm.modules.linkedin_send.models import LinkedInSendRepRecord, LinkedInSendSettingsRecord
from gtm.modules.linkedin_send.vocabulary import DEFAULTS, HARD_MAX, MIN_DELAY_FLOOR, OFF, RETRY_AFTER
from gtm.modules.sequences import timing
from gtm.platform.errors import Unprocessable

_ONE = 1
# Watchtower checks in every 5 minutes while it's on. Three missed check-ins means it isn't running (spec 40.5).
NOT_RUNNING_AFTER = timedelta(minutes=15)
_DRIVE_HOSTS = ("drive.google.com", "docs.google.com")
DOWNLOAD_KEYS = ("download_link", "download_version", "download_notes")
_DRIVE_FILE = (re.compile(r"/file/d/([\w-]+)"), re.compile(r"[?&]id=([\w-]+)"))


async def row_of(session: AsyncSession) -> LinkedInSendSettingsRecord:
    await session.execute(insert(LinkedInSendSettingsRecord).values(id=_ONE, settings={}).on_conflict_do_nothing(index_elements=["id"]))
    return await session.get(LinkedInSendSettingsRecord, _ONE, populate_existing=True)  # type: ignore[return-value]


def limits_in(stored: dict[str, Any] | None) -> dict[str, Any]:
    """What's stored over the defaults, never past a hard maximum, whatever's been saved."""
    merged = {**DEFAULTS, **(stored or {})}
    for key, ceiling in HARD_MAX.items():
        merged[key] = min(int(merged[key]), ceiling)
    merged["min_delay_s"] = max(int(merged["min_delay_s"]), MIN_DELAY_FLOOR)
    merged["max_delay_s"] = max(int(merged["max_delay_s"]), merged["min_delay_s"])
    return merged


async def load(session: AsyncSession) -> dict[str, Any]:
    row = await session.get(LinkedInSendSettingsRecord, _ONE)
    return limits_in(row.settings if row else None)


def checked(change: dict[str, Any]) -> dict[str, Any]:
    for key, ceiling in HARD_MAX.items():
        if int(change[key]) > ceiling:
            raise Unprocessable(f"{key.replace('_', ' ').capitalize()} can't go above {ceiling}.")
    if int(change["min_delay_s"]) < MIN_DELAY_FLOOR:
        raise Unprocessable(f"The shortest pause can't be under {MIN_DELAY_FLOOR} seconds.")
    if int(change["min_delay_s"]) > int(change["max_delay_s"]):
        raise Unprocessable("The shortest pause can't be longer than the longest.")
    if timing.hhmm(change["hours_start"], time(8)) >= timing.hhmm(change["hours_end"], time(18)):
        raise Unprocessable("The working hours have to start before they end.")
    link = (change.get("download_link") or "").strip()
    file_id = drive_file_id(link)
    if link and file_id is None:
        raise Unprocessable("That isn't a Google Drive file link.")
    notes = " ".join((change.get("download_notes") or "").split())
    return {**change, "download_link": f"https://drive.google.com/file/d/{file_id}/view" if file_id else None, "download_version": change.get("download_version") or None, "download_notes": notes or None}


def drive_file_id(link: str | None) -> str | None:
    """From any form of Drive file link (spec 42.4): /file/d/<id>/view, open?id=<id> or uc?id=<id>."""
    parsed = urlparse((link or "").strip())
    if parsed.hostname not in _DRIVE_HOSTS:
        return None
    return next((found[1] for pattern in _DRIVE_FILE if (found := pattern.search(f"{parsed.path}?{parsed.query}"))), None)


def download_url(limits: dict[str, Any]) -> str | None:
    """Downloads the file rather than opening Drive's preview."""
    file_id = drive_file_id(limits.get("download_link"))
    return f"https://drive.google.com/uc?export=download&id={file_id}" if file_id else None


async def rep_of(session: AsyncSession, user_id: uuid.UUID) -> LinkedInSendRepRecord:
    await session.execute(insert(LinkedInSendRepRecord).values(user_id=user_id).on_conflict_do_nothing(index_elements=["user_id"]))
    return await session.get(LinkedInSendRepRecord, user_id, populate_existing=True)  # type: ignore[return-value]


def note_client(rep: LinkedInSendRepRecord, client: str | None) -> None:
    """Every poll says what it is (X-Beacon-Client: watchtower/0.4.6): the last client and the version are both refreshed, so the card and any 'too old' check never read a stale number."""
    if client:
        rep.last_client = client[:100]
        if number := versions.number_of(client):
            rep.watchtower_version = number[:16]


def active_pause(rep: LinkedInSendRepRecord | None, now: datetime) -> datetime | None:
    """When the rep's pause ends, if one is running. A Watchtower that only reads (0.3.9 and later) is never paused: it sends nothing, and a pause would stop its Mark sent checks being served (13 Nov)."""
    if rep is None or rep.paused_until is None or rep.paused_until <= now or versions.reads_only(rep.watchtower_version or rep.last_client):
        return None
    return rep.paused_until


def is_on(limits: dict[str, Any], rep: LinkedInSendRepRecord | None) -> bool:
    return bool(limits["enabled"]) and rep is not None and rep.enabled and rep.mode != OFF


def has_watchtower(rep: LinkedInSendRepRecord | None) -> bool:
    """It has checked in from their browser at least once. Turned on without it, a rep's campaign steps would wait on nothing."""
    return rep is not None and rep.last_poll_at is not None


def needs_update(limits: dict[str, Any], rep: LinkedInSendRepRecord | None) -> bool:
    """Watchtower sends for them, and theirs is too old to be given anything. Someone who hasn't connected one has nothing to update."""
    return is_on(limits, rep) and has_watchtower(rep) and not versions.may_send(rep.last_client, limits["min_version"])


async def stop_if_out_of_date(session: AsyncSession, user_id: uuid.UUID | None) -> None:
    """A rep on an old Watchtower updates it before sending anything, email or LinkedIn. Logging what's already gone isn't sending, so it stays open."""
    rep = await session.get(LinkedInSendRepRecord, user_id) if user_id else None
    limits = await load(session)
    if needs_update(limits, rep):
        raise Unprocessable(f"Update Watchtower to {limits['min_version']} first. You're on {versions.number_of(rep.last_client) or 'an older version'}, and nothing can be sent from here until it's updated.")


async def sending_on(session: AsyncSession, user_id: uuid.UUID | None) -> bool:
    """Whether this rep's LinkedIn steps go through Watchtower. Otherwise they stay manual tasks."""
    if user_id is None:
        return False
    rep = await session.get(LinkedInSendRepRecord, user_id)
    return is_on(await load(session), rep) and has_watchtower(rep)


async def sends_for(session: AsyncSession, user_id: uuid.UUID | None) -> bool:
    """Whether Watchtower will itself send this rep's LinkedIn steps: sending is on for them and their Watchtower is one that sends (0.3.9 and later only read their screen)."""
    if not await sending_on(session, user_id):
        return False
    rep = await session.get(LinkedInSendRepRecord, user_id)
    return not versions.reads_only((rep.watchtower_version or rep.last_client) if rep else None)


def zone_of(rep: LinkedInSendRepRecord | None) -> Any:
    return timing.zone((rep.timezone_set or rep.timezone) if rep else None, "America/Los_Angeles")


def in_hours(limits: dict[str, Any], rep: LinkedInSendRepRecord | None, now: datetime) -> bool:
    """Weekdays, inside the working hours, in the zone they work in, unless they've chosen any time in Watchtower."""
    if rep is not None and rep.any_hours:
        return True
    local = now.replace(tzinfo=timing.UTC).astimezone(zone_of(rep))
    return local.weekday() < 5 and timing.hhmm(limits["hours_start"], time(8)) <= local.time() < timing.hhmm(limits["hours_end"], time(18))


def next_working_morning(rep: LinkedInSendRepRecord | None, limits: dict[str, Any], now: datetime) -> datetime:
    zone = zone_of(rep)
    day = now.replace(tzinfo=timing.UTC).astimezone(zone).date() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return datetime.combine(day, timing.hhmm(limits["hours_start"], time(8)), tzinfo=zone).astimezone(timing.UTC).replace(tzinfo=None)


def next_try(rep: LinkedInSendRepRecord | None, limits: dict[str, Any], now: datetime) -> datetime:
    """When a failed send goes again: at least half an hour on, and inside their working hours (spec 40.6)."""
    return first_in_hours(rep, limits, now + RETRY_AFTER)


def first_in_hours(rep: LinkedInSendRepRecord | None, limits: dict[str, Any], soon: datetime) -> datetime:
    """The first moment from ``soon`` inside the rep's working hours."""
    if in_hours(limits, rep, soon):
        return soon
    local = soon.replace(tzinfo=timing.UTC).astimezone(zone_of(rep))
    start = timing.hhmm(limits["hours_start"], time(8))
    if local.weekday() < 5 and local.time() < start:
        return datetime.combine(local.date(), start, tzinfo=zone_of(rep)).astimezone(timing.UTC).replace(tzinfo=None)
    return next_working_morning(rep, limits, soon)


def working_days_since(rep: LinkedInSendRepRecord | None, since: datetime, now: datetime) -> int:
    """Whole working days between two moments, in the rep's own calendar."""
    zone = zone_of(rep)
    day = since.replace(tzinfo=timing.UTC).astimezone(zone).date()
    last = now.replace(tzinfo=timing.UTC).astimezone(zone).date()
    count = 0
    while day < last:
        day += timedelta(days=1)
        count += day.weekday() < 5
    return count


def week_start(rep: LinkedInSendRepRecord | None, now: datetime) -> datetime:
    """Monday's midnight where the rep is, as UTC naive."""
    zone = zone_of(rep)
    today = now.replace(tzinfo=timing.UTC).astimezone(zone).date()
    return datetime.combine(today - timedelta(days=today.weekday()), time(0), tzinfo=zone).astimezone(timing.UTC).replace(tzinfo=None)
