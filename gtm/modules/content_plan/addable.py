"""The channels "Add an unplanned piece" may offer: every channel on the new flow that is set up and approved (channel_ready) and Active, except a Project (a project is made once and is not a piece).
Read only. The Plan page's Channel filter keeps its own list (the channels that have slots); this one does not depend on any slot existing."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import channel_flow, flag, output_goal
from gtm.modules.marketing_plan import channel_types


def is_project(name: str | None) -> bool:
    entry = channel_types.entry_of(name)
    return bool(entry and entry.type == "project")


async def addable(session: AsyncSession) -> list[str]:
    on = await flag.channels_on(session)
    out: list[str] = []
    for name in sorted({n for k, n in (await flag.shown_names(session)).items() if k in on}, key=flag.norm):  # the displayed name, once per channel
        row = await flag.channel_of(session, name)
        if row is None or is_project(row.name) or output_goal.status_of(row) != "active":
            continue
        if (await channel_flow.is_ready(session, row))[0]:
            out.append(name)
    return out
