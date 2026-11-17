"""The seam to the content backlog (X-8, the Marketing workspace's). With the backlog module missing, or a channel with no accepted idea, the reads answer None and nothing changes.

The Marketing workspace session fills the three bodies below (X-8):
  next_item(session, channel)      -> the next accepted item for the channel, or None (the run is then made without a theme, as today)
  accepted_count(session, channel) -> how many accepted items wait for the channel, or None while there is no backlog
  mark_used(session, item, run)    -> take the item out of the backlog for that run
The three calls below are filled by gtm.modules.marketing_backlog.seam (X-8); with that module missing or failing they answer None as before.
When a run is started from an item its theme and notes fill the run, so the agent can draft at once.

'Backlog running low' (here): after each runner pass, a channel with a Target output and a known accepted count that is smaller than the runs its next four weeks need
gets ONE open task for its owner; it closes itself when the count is enough again. Skipped while accepted_count is None.
"""
from __future__ import annotations

import importlib
import logging
import math
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.events.checklist import due_at_for
from gtm.modules.marketing_plan import target
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace

log = logging.getLogger(__name__)
SEAM = "gtm.modules.marketing_backlog.seam"  # the Marketing workspace's side (X-8); found by name so either side can be missing
LOOKAHEAD_DAYS = 28
LOW_SOURCE = "content_backlog_low"


@dataclass(frozen=True)
class BacklogItem:
    id: uuid.UUID
    theme: str
    notes: str | None = None


async def _ask(name: str, session: AsyncSession, *args):
    """Call the backlog's function ``name``; None when the backlog module is not there or the call fails (a failure never stops the runner). A savepoint keeps a failed read from spoiling the sweep's transaction."""
    try:
        provider = importlib.import_module(SEAM)
    except ImportError:
        return None
    try:
        async with session.begin_nested():
            return await getattr(provider, name)(session, *args)
    except Exception:  # noqa: BLE001 - the seam must never break the daily sweep
        log.exception("content backlog seam %s failed", name)
        return None


async def next_item(session: AsyncSession, channel: ChannelRecord | None) -> BacklogItem | None:
    return await _ask("next_item", session, channel)


async def accepted_count(session: AsyncSession, channel: ChannelRecord) -> int | None:
    return await _ask("accepted_count_if_on", session, channel)  # None while the held switch is OFF (marketing_backlog.seam): no 'running low' task follows the real count


async def mark_used(session: AsyncSession, item: BacklogItem, run: Run) -> None:
    await _ask("mark_used", session, item, run)


def runs_needed(count: int | None, per: str | None, days: int = LOOKAHEAD_DAYS) -> int:
    """How many runs a target starts in the next ``days`` days; a once target needs one."""
    if per == "once":
        return 1
    gap = target.days_between(count, per)
    return math.ceil(days / gap) if gap else 0


def _key(channel_id: uuid.UUID) -> str:
    return f"backlog_low:{channel_id}"


async def check_low(session: AsyncSession, now: datetime) -> int:
    """Open or close each channel's 'Backlog running low' task. Returns how many were opened. The caller commits."""
    opened = 0
    rows = (await session.execute(select(ChannelRecord, MotionRecord).join(MotionRecord, MotionRecord.id == ChannelRecord.motion_id).where(ChannelRecord.target_per.is_not(None)))).all()
    for channel, motion in rows:
        have = await accepted_count(session, channel)
        if have is None:
            continue
        need = runs_needed(channel.target_count, channel.target_per)
        key = _key(channel.id)
        open_id = await session.scalar(select(tasks.c.id).where(tasks.c.system_key == key, tasks.c.status == "open"))
        if have >= need and open_id is not None:
            await session.execute(update(tasks).where(tasks.c.id == open_id).values(status="completed", completed_at=now, updated_at=now))
        elif have < need and open_id is None and channel.owner_user_id is not None:
            task_id = uuid.uuid4()
            await session.execute(tasks.insert().values(
                id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=f"Backlog running low: {channel.name}", status="open", priority="medium", source=LOW_SOURCE,
                description=f"{have} accepted item(s) wait for {channel.name}; its target ({target.label(channel.target_count, channel.target_per)}) needs about {need} in the next {LOOKAHEAD_DAYS // 7} weeks. Accept more items.",
                system_key=key, due_at=await due_at_for(session, channel.owner_user_id, now.date()), assigned_to_id=channel.owner_user_id, created_by_id=channel.owner_user_id, program=motion.program_value,
                channel=channel.name, created_at=now, updated_at=now, workspace=workspace.MARKETING))  # fmt: skip
            opened += 1
    return opened


async def theme_for(session: AsyncSession, run: Run, channel: ChannelRecord | None) -> None:
    """Start the run from the channel's next accepted item, when there is one."""
    item = await next_item(session, channel)
    if item is not None:
        run.theme, run.notes = item.theme, item.notes
        await mark_used(session, item, run)

