"""Match a template to the plan's channel by a loose key, and read that channel's owner (X-5 fix, 18 Nov).

The plan names its channels with counts and notes ('Pillar pages (5)', 'Comparison pages (5 new)', 'Review sites (G2, Capterra, Gartner Peer Insights)'), so the template's plain label never equalled the name. Matching ignores case, spacing, punctuation, '&' versus 'and', and any trailing parenthetical. The channel a sequence stores is the PLAN channel's actual name, so the runner, chains and gates read it.
"""
from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import roles
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.tasks.marketing import ENTITY, FIELD
from gtm.platform import picklists

_TRAILING = re.compile(r"\s*\([^()]*\)\s*$")


def key_of(text: str | None) -> str:
    """'Pillar pages (5)' and 'pillar  pages' are one key; so are 'Q & A' and 'q and a'."""
    value = (text or "").strip()
    while (stripped := _TRAILING.sub("", value)) != value:
        value = stripped
    value = value.lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


async def plan_channel_names(session: AsyncSession, program: str | None = None) -> tuple[bool, list[str]]:
    """(whether the Marketing programs list is set up at all, the channel names on it: the program's, or every program's when none is given)."""
    options = await picklists.options(session, ENTITY, FIELD)
    if not options:
        return False, []
    pool = [o for o in options if o.value == program] if program else list(options)
    names: list[str] = []
    for option in pool:
        for name in option.items or []:
            if name not in names:
                names.append(name)
    return True, names


async def matching(session: AsyncSession, template_channel: str, program: str | None = None) -> tuple[bool, list[str]]:
    """(list set up, the plan channels this template's channel matches)."""
    listed, names = await plan_channel_names(session, program)
    wanted = key_of(template_channel)
    return listed, [name for name in names if key_of(name) == wanted]


async def channel_owner(session: AsyncSession, channel: str) -> uuid.UUID | None:
    """The plan channel's owner the way the Control panel reads it: the chosen person, else whoever holds its owner role. None when it has neither."""
    wanted = key_of(channel)
    rows = (await session.scalars(select(ChannelRecord).order_by(ChannelRecord.sort_order))).all()
    for row in rows:
        if key_of(row.name) != wanted:
            continue
        if row.owner_user_id is not None:
            return row.owner_user_id
        if row.owner_role:
            found = await roles.resolve(session, row.owner_role)
            if found is not None:
                return found
    return None
