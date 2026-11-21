"""The Marketing backlog's side of X-9's seam (gtm/modules/content_sequences/backlog.py): the three reads the runner and the 'Backlog running low' task make.

M4's file finds this module by name (importlib) and answers None when it is missing or fails, so neither side needs the other to be there. Nothing here sends, posts or starts a Studio run.
  next_item(session, channel)      -> the channel's next Accepted idea (oldest accepted first), or None
  accepted_count(session, channel) -> how many Accepted ideas wait for the channel (0 when none)
  mark_used(session, item, run)    -> Scheduled, with the sequence, run and piece it went into (the same trail as theme.take_next)
Ideas waiting for the approval step are not Accepted for this purpose: they are neither offered nor counted.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.marketing_backlog import service, theme
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.types import utc_now_naive


FOLLOW_KEY = "backlog_low_follows_count"  # in the Marketing settings blob (no migration): {"on": bool}. HELD: OFF unless someone sets it, so the 'Backlog running low' task opens only as before the seam.


async def follows_count(session: AsyncSession) -> bool:
    return bool(((await load_settings(session)).event_sweeps or {}).get(FOLLOW_KEY, {}).get("on"))


@dataclass(frozen=True)
class SeamItem:
    """What the runner needs of an idea: the same three fields as content_sequences.backlog.BacklogItem."""

    id: uuid.UUID
    theme: str
    notes: str | None = None


def _ready(channel_id: uuid.UUID):
    return (Item.channel_id == channel_id, Item.status == "accepted", Item.awaiting_approval.is_(False))


async def next_item(session: AsyncSession, channel) -> SeamItem | None:
    if channel is None:
        return None
    item = await session.scalar(select(Item).where(*_ready(channel.id)).order_by(Item.accepted_at, Item.id).limit(1))
    return None if item is None else SeamItem(id=item.id, theme=item.title, notes=theme.notes_for(item))


async def accepted_count(session: AsyncSession, channel) -> int:
    return (await session.scalar(select(func.count()).where(*_ready(channel.id)))) or 0


async def mark_used(session: AsyncSession, item, run: Run) -> None:
    """Take the idea out of the queue for this run. If it is no longer Accepted (another run took it first) nothing changes."""
    row = await session.scalar(select(Item).where(Item.id == item.id, Item.status == "accepted").with_for_update())
    if row is None:
        return
    now = utc_now_naive()
    seq = await session.get(Sequence, run.sequence_id) if run.sequence_id is not None else None  # a run with no sequence (a new-flow channel's) reads 'a sequence'
    row.status, row.sequence_id, row.run_id, row.piece_id, row.updated_at = "scheduled", run.sequence_id, run.id, run.piece_id, now
    service.log(session, row, None, "scheduled", f"Taken as the theme of {seq.name if seq else 'a run'} ({run.period_start.isoformat()}).", now)


async def accepted_count_if_on(session: AsyncSession, channel) -> int | None:
    """What 'Backlog running low' reads: the real count only while the held switch is ON; otherwise None (unknown: no task opens)."""
    return await accepted_count(session, channel) if await follows_count(session) else None
