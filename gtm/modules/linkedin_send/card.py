"""The Watchtower card in Settings → Connections (spec 42.1, 42.4 and 42.5): how someone's Watchtower is doing, from what it last told the server, and where to get it."""
from __future__ import annotations

import uuid
from datetime import datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import tell
from gtm.modules.linkedin_send import queue, settings as send_settings, versions
from gtm.modules.linkedin_send.models import LinkedInSendRepRecord
from gtm.modules.linkedin_send.schemas import SalesNavLine, WatchtowerCard
from gtm.modules.linkedin_send.vocabulary import OFF
from gtm.modules.prospects.zones import REGIONS, region_of
from gtm.modules.sequences import timing
from gtm.modules.watchtower.models import SalesNavPersonRecord
from gtm.platform.identity import UserRecord

WATCHTOWER = "watchtower"
OFF_FOR_EVERYONE = "An admin has LinkedIn sending off for everyone. Your LinkedIn steps stay tasks you do by hand."
OFF_FOR_YOU = "An admin has LinkedIn sending off for you. Your LinkedIn steps stay tasks you do by hand."
OFF_IN_WATCHTOWER = "You turned LinkedIn sending off in Watchtower. Click Turn on in Watchtower to start again."
TROUBLE = "watchtower_download"
_ADMINS = ("admin", "superadmin")


def _clock(text: str) -> str:
    moment = timing.hhmm(text, time(8))
    hour = moment.hour % 12 or 12
    return f"{hour}{f':{moment.minute:02d}' if moment.minute else ''} {'am' if moment.hour < 12 else 'pm'}"


def hours_of(limits: dict[str, Any], rep: LinkedInSendRepRecord | None) -> str:
    if rep is not None and rep.any_hours:
        return "any time"
    zone = str(send_settings.zone_of(rep))
    region = region_of(zone)
    return f"{_clock(limits['hours_start'])} to {_clock(limits['hours_end'])} {REGIONS[region] if region not in ('other', 'unknown') else zone}"


def _ours(client: str | None) -> str | None:
    return client if client and WATCHTOWER in client.lower() else None


async def card_for(session: AsyncSession, user_id: uuid.UUID, now: datetime) -> WatchtowerCard:
    limits = await send_settings.load(session)
    rep = await session.get(LinkedInSendRepRecord, user_id)
    salesnav = await session.get(SalesNavPersonRecord, user_id)
    # Watchtower checks in for LinkedIn sending and for Sales Navigator. Either says it's there.
    seen = [(at, client) for at, client in ((rep.last_poll_at if rep else None, rep.last_client if rep else None), (salesnav.updated_at if salesnav and _ours(salesnav.last_client) else None, salesnav.last_client if salesnav else None)) if at]
    checked_in, client = max(seen, key=lambda pair: pair[0]) if seen else (None, None)
    latest = limits.get("download_version")
    state, reason = _state(limits, rep, checked_in, client, now)
    return WatchtowerCard(
        state=state, version=versions.number_of(client), min_version=limits["min_version"], checked_in_at=checked_in, hours=hours_of(limits, rep),
        connects_today=(await queue.counts(session, rep, user_id, now))["connects_today"], connect_cap=limits["daily_connect_cap"], off_reason=reason,
        download_url=send_settings.download_url(limits), latest_version=latest, whats_new=limits.get("download_notes"),
        update_available=state != "update_needed" and bool(latest) and versions.older_than(client, latest),
        salesnav=SalesNavLine(last_sync_at=salesnav.last_sync_at, calibrated=salesnav.calibration_at is not None, saves_on=salesnav.enabled and salesnav.saves_enabled) if salesnav else None,
    )  # fmt: skip


def _state(limits: dict[str, Any], rep: LinkedInSendRepRecord | None, checked_in: datetime | None, client: str | None, now: datetime) -> tuple[str, str | None]:
    if checked_in is None:
        return "not_installed", None
    if not versions.may_send(client, limits["min_version"]):
        return "update_needed", None
    if not limits["enabled"]:
        return "off", OFF_FOR_EVERYONE
    if rep is None or not rep.enabled:
        return "off", OFF_FOR_YOU
    if rep.mode == OFF:
        return "off", OFF_IN_WATCHTOWER
    if now - checked_in <= send_settings.NOT_RUNNING_AFTER:
        return "running", None
    return ("not_running", None) if send_settings.in_hours(limits, rep, now) else ("resting", None)


async def download_trouble(session: AsyncSession, user_id: uuid.UUID, now: datetime) -> int:
    """Someone's download didn't start: each admin hears once per file, as the file most likely isn't shared with Beacon.li."""
    limits = await send_settings.load(session)
    file_id = send_settings.drive_file_id(limits.get("download_link"))
    if file_id is None:
        return 0
    who = await session.scalar(select(UserRecord.name).where(UserRecord.id == user_id))
    admins = (await session.scalars(select(UserRecord.id).where(UserRecord.is_active.is_(True), UserRecord.role.in_(_ADMINS)))).all()
    told = 0
    for admin in admins:
        told += await tell.bell(
            session, admin, TROUBLE, "Watchtower download didn't start", f"{who or 'A rep'} couldn't download Watchtower. Share the file with Beacon.li (anyone at Beacon with the link), then check it in Settings → Agents & Workflows → LinkedIn sending.",
            None, now, dedupe=f"{TROUBLE}:{file_id}", url="/settings/agents",
        )  # fmt: skip
    await session.commit()
    return told
