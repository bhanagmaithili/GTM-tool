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


def _family(channel: str | None) -> str | None:
    """The kind of channel a person was reached or answered on: both LinkedIn step kinds are LinkedIn."""
    return "linkedin" if channel and channel.startswith("linkedin") else channel


def answered(channel: str | None, replies: list[Reply]) -> list[str]:
    """Replies that came back on another channel than the one the campaign reached the person by: "2 · reached by email / answered by call". Same wording for LinkedIn and calls; the same channel says nothing extra."""
    by: dict[str, int] = {}
    for reply in replies:
        if reply.source and _family(reply.source) != _family(channel):
            by[reply.source] = by.get(reply.source, 0) + 1
    reached = (channel_label(channel) if channel else "not recorded").lower()
    return [f"{count} · reached by {reached} / answered by {channel_label(source).lower()}" for source, count in sorted(by.items())]


def channel_label(channel: str | None) -> str:
    return {"call": "call", "linkedin": "LinkedIn", "email": "email"}.get(_family(channel) or "", channels.label(channel))


def _line(key: str, label: str, channel: str | None, sends: list[Send], replies: list[Reply], reps: list[ChannelLine] | None = None, bounces: list[Send] | None = None) -> ChannelLine:
    note = channels.note(channel, sends) or (f"{len(bounces)} bounced" if bounces and channel == "email" else None)
    return ChannelLine(**_row(key, label, sends, replies, bounces=bounces or ()).model_dump(), channel=channel, note=note, answered=answered(channel, replies), reps=reps or [])


def lines(parent: str, sends: list[Send], replies: list[Reply], names: dict[uuid.UUID | None, str], rep_level: bool, bounces: list[Send] | None = None) -> list[ChannelLine]:
    out = []
    bounces = bounces or []
    for channel in sorted({x.channel for x in (*sends, *replies, *bounces)}, key=channels.order):
        mine, back, bounced = [s for s in sends if s.channel == channel], [r for r in replies if r.channel == channel], [b for b in bounces if b.channel == channel]
        key = f"{parent}|ch:{channel or 'none'}"
        people = sorted({x.rep_id for x in (*mine, *back, *bounced)}, key=lambda rep: (rep is None, names.get(rep, "~"))) if rep_level else []
        reps = [
            _line(f"{key}|by:{rep or 'none'}", names.get(rep, "Not recorded"), channel, [s for s in mine if s.rep_id == rep], [r for r in back if r.rep_id == rep], bounces=[b for b in bounced if b.rep_id == rep])
            for rep in people
        ]  # fmt: skip
        out.append(_line(key, channels.label(channel), channel, mine, back, reps, bounced))
    return out


async def breakups(session: AsyncSession, window: Window, reps: list[uuid.UUID], parents: list[str], rep_level: bool) -> CampaignBreakups:
    """Each asked row by channel and rep, from one read of the facts however many rows are open."""
    found = await facts(session, window, reps)
    names = await _rep_names(session, {x.rep_id for x in (*found.sends, *found.replies)}) if rep_level else {}
    out = []
    for parent in list(dict.fromkeys(parents))[:MOST_ROWS]:
        scope, _, key = parent.partition("~")
        inside = [x for x in (*found.sends, *found.replies) if (scope == "all" or str(x.sequence_id) == scope) and _matches(x, key or "all")]
        gone = [b for b in found.bounces if (scope == "all" or str(b.sequence_id) == scope) and _matches(b, key or "all")]
        out.append(Breakup(parent=parent, channels=lines(key or "all", [x for x in inside if isinstance(x, Send)], [x for x in inside if isinstance(x, Reply)], names, rep_level, gone)))
    return CampaignBreakups(breakups=out, rep_level=rep_level)
