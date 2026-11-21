"""The viewer's triggered steps: only channels with the new flow ON, only what is on the viewer now. Flag off everywhere = nothing."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_myday import adapter
from gtm.modules.content_myday.schemas import StepLine, StepLines
from gtm.modules.marketing_plan import program_match, workflows
from gtm.modules.marketing_plan.models import ChannelRecord


async def new_flow_channels(session: AsyncSession) -> dict[str, ChannelRecord]:
    """Channels with the per-channel new flow ON, by loose name key (a piece names its channel as text, e.g. 'Pillar pages (5)')."""
    rows = (await session.scalars(select(ChannelRecord).where(ChannelRecord.new_flow.is_(True)))).all()
    return {program_match.channel_key(c.name, loose=True): c for c in rows}


async def lines(session: AsyncSession, viewer_id: uuid.UUID, today: date, access: dict[str, bool] | None = None) -> StepLines:
    channels = await new_flow_channels(session)
    if not channels:
        return StepLines(lines=[])
    steps_of: dict[uuid.UUID, list[str]] = {}
    for channel in channels.values():  # the channel's own steps (its template or the type's default), switched-off ones left out
        steps_of[channel.id] = [s.name for s in (await workflows.detail(session, channel.id)).steps if s.on]
    names = {c.id: c.name for c in channels.values()}
    attention = await adapter.attention_on(session, viewer_id, channels, steps_of, today)
    mine = {a.target_id for a in attention}  # one line per piece: Needs attention replaces its normal current-step line
    found = [*attention, *(p for p in await adapter.pieces_on(session, viewer_id, channels, steps_of, today) if p.target_id not in mine), *await adapter.slots_on(session, viewer_id, channels, steps_of, today, access or {}), *await adapter.projects_on(session, viewer_id, channels, today)]
    found.sort(key=lambda s: (s.due_on is None, s.due_on or date.max, s.title.lower(), s.target_id))
    return StepLines(lines=[StepLine(key=f"{s.kind}:{s.id}{s.suffix}", kind=s.kind, title=s.title, channel=names[s.channel_id], channel_id=s.channel_id, step=s.step, due_on=s.due_on, state=s.state, sentence=s.sentence,
                                     screen=s.screen, target_id=s.target_id, is_test=s.is_test) for s in found])  # type: ignore[arg-type]
