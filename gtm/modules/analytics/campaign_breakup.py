"""A funnel row opened by channel, then by rep (Rakesh, 15 Nov 2026): overall > channel > rep within that channel.

The lines are the row's own sends and replies split by the one channel and the one rep each carries, so every column adds up to the row
above. What has no channel or no rep shows as "Not recorded" rather than being left out. A line's key is its row's key with ``|ch:`` and
``|by:`` added, so a number on a line opens the same list of people the row's does.
"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import campaign_channels as channels
from gtm.modules.analytics.campaign_funnel import Reply, Send, _matches, _rep_names, _row, facts
from gtm.modules.analytics.funnel_schemas import Breakup, CampaignBreakups, ChannelLine
from gtm.modules.analytics.window import Window

MOST_ROWS = 60


def _line(key: str, label: str, channel: str | None, sends: list[Send], replies: list[Reply], reps: list[ChannelLine] | None = None) -> ChannelLine:
    return ChannelLine(**_row(key, label, sends, replies).model_dump(), channel=channel, note=channels.note(channel, sends), reps=reps or [])


def lines(parent: str, sends: list[Send], replies: list[Reply], names: dict[uuid.UUID | None, str], rep_level: bool) -> list[ChannelLine]:
    out = []
    for channel in sorted({x.channel for x in (*sends, *replies)}, key=channels.order):
        mine, back = [s for s in sends if s.channel == channel], [r for r in replies if r.channel == channel]
        key = f"{parent}|ch:{channel or 'none'}"
        people = sorted({x.rep_id for x in (*mine, *back)}, key=lambda rep: (rep is None, names.get(rep, "~"))) if rep_level else []
        reps = [
            _line(f"{key}|by:{rep or 'none'}", names.get(rep, "Not recorded"), channel, [s for s in mine if s.rep_id == rep], [r for r in back if r.rep_id == rep])
            for rep in people
        ]  # fmt: skip
        out.append(_line(key, channels.label(channel), channel, mine, back, reps))
    return out


async def breakups(session: AsyncSession, window: Window, reps: list[uuid.UUID], parents: list[str], rep_level: bool) -> CampaignBreakups:
    """Each asked row by channel and rep, from one read of the facts however many rows are open."""
    found = await facts(session, window, reps)
    names = await _rep_names(session, {x.rep_id for x in (*found.sends, *found.replies)}) if rep_level else {}
    out = []
    for parent in list(dict.fromkeys(parents))[:MOST_ROWS]:
        scope, _, key = parent.partition("~")
        inside = [x for x in (*found.sends, *found.replies) if (scope == "all" or str(x.sequence_id) == scope) and _matches(x, key or "all")]
        out.append(Breakup(parent=parent, channels=lines(key or "all", [x for x in inside if isinstance(x, Send)], [x for x in inside if isinstance(x, Reply)], names, rep_level)))
    return CampaignBreakups(breakups=out, rep_level=rep_level)
