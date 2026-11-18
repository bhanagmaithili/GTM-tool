"""The guarded auto-ask for "<Channel> needs a theme": when a channel has nothing to review and nothing Up next and its next run is close, the CRM may ask the Marketing agent (Studio slot
``marketing.intel_suggest``) for ideas for THAT channel. This spends a Studio run, so it has its own admin switch, ``backlog_auto_suggest.on`` in the Marketing settings blob, OFF by default;
only Rakesh's word turns it on. Everything below is also the dry count an admin sees BEFORE switching it on ("would ask N channels").

Never asked when ANY of these holds: the switch is off, the slot is off or not ready, the channel has any idea To review (waiting ones too) or Up next, the next run is not near, a run for the
channel is already on its way, one was queued for it in the last 6 days, or this period was already asked (idempotency key ``auto:<channel>:<period>``, kept in the run's request, so a sweep
that runs every hour asks once). At most AUTO_PASS_CAP channels per pass and AUTO_DAY_CAP per day. The agent's answer only adds Suggested ideas; nothing is accepted, sent or posted.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_backlog import intel, ordering, todo
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.settings import load as load_settings

log = logging.getLogger(__name__)
KEY = "backlog_auto_suggest"  # in the Marketing settings blob: {"on": bool}
AUTO_PASS_CAP = 5
AUTO_DAY_CAP = 10


async def switch_on(session: AsyncSession) -> bool:
    return bool(((await load_settings(session)).event_sweeps or {}).get(KEY, {}).get("on"))


async def set_on(session: AsyncSession, on: bool) -> None:
    row = await load_settings(session)
    row.event_sweeps = {**(row.event_sweeps or {}), KEY: {"on": on}}


def auto_key(channel: ChannelRecord, period) -> str:  # noqa: ANN001
    return f"auto:{channel.id}:{period.isoformat()}"


async def _recently_asked(session: AsyncSession, channel: ChannelRecord, now: datetime, key: str) -> bool:
    """A run for this channel in the last 6 days (by anyone), or one already made for this very period."""
    runs = select(StudioRunRecord.id).where(StudioRunRecord.job_slot == intel.SLOT, StudioRunRecord.request["channel_id"].astext == str(channel.id))
    if await session.scalar(runs.where(StudioRunRecord.queued_at >= now - intel.WEEKLY_GAP).limit(1)) is not None:
        return True
    return await session.scalar(runs.where(StudioRunRecord.request["auto_key"].astext == key).limit(1)) is not None


async def candidates(session: AsyncSession, now: datetime) -> list[tuple[ChannelRecord, str]]:
    """The channels that would be asked right now, with their period keys, ignoring the two switches and the slot (the dry count shows these)."""
    out = []
    for channel in (await session.scalars(select(ChannelRecord).order_by(ChannelRecord.sort_order, ChannelRecord.name))).all():
        if not await todo.eligible(session, channel) or await todo.owner_of(session, channel) is None:
            continue
        review, waiting, up_next = await todo._counts(session, channel.id)  # noqa: SLF001
        if review or waiting or up_next:
            continue
        run = await ordering._next_run(session, channel, None)  # noqa: SLF001
        if not (run and run.needs_theme_by and run.needs_theme_by <= (now + timedelta(days=todo.NEAR_DAYS)).date()):
            continue
        key = auto_key(channel, run.needs_theme_by)
        if await intel._active_run(session, channel.id) is not None or await _recently_asked(session, channel, now, key):  # noqa: SLF001
            continue
        out.append((channel, key))
    return out


async def would_ask(session: AsyncSession, now: datetime) -> list[str]:
    """The dry count for an admin: the names of the channels the auto-ask would ask right now (spends nothing)."""
    return [c.name for c, _ in await candidates(session, now)]


async def _asked_today(session: AsyncSession, now: datetime) -> int:
    return (await session.scalar(select(func.count()).where(StudioRunRecord.job_slot == intel.SLOT, StudioRunRecord.request["auto_key"].astext.is_not(None), StudioRunRecord.queued_at >= now - timedelta(days=1)))) or 0


async def run(session: AsyncSession, now: datetime) -> dict:
    """The daily pass. Nothing at all while the switch is off or the slot is not ready. The caller commits."""
    if not await switch_on(session):
        return {"asked": 0, "reason": "switch off"}
    if await intel.unavailable(session) is not None:
        return {"asked": 0, "reason": "slot off"}
    room = min(AUTO_PASS_CAP, AUTO_DAY_CAP - await _asked_today(session, now))
    asked = 0
    for channel, key in (await candidates(session, now))[: max(room, 0)]:
        made = await intel.queue_for(session, channel, None, now)
        if made is None:
            continue
        made.request = {**(made.request or {}), "auto_key": key}  # the idempotency key: this channel and period are never asked twice
        asked += 1
    log.info("backlog auto-ask: asked %s channel(s)", asked)
    return {"asked": asked}
