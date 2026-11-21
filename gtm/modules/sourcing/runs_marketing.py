"""The Marketing workspace's Studio slots, in one place so `runs.py` stays under the file-length limit.

`BUILDERS` maps a slot to the module whose `build(session, run, now)` makes its request; `FINISH` maps a slot to the
`finish(session, run, *, status, output, error, now, partial)` that takes its answer. `runs.py` merges both with one line each.
Every slot here is seeded OFF; nothing in this file starts a run.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy import review_ask_slot
from gtm.modules.content import publish_studio
from gtm.modules.content_sequences import agent as content_agent
from gtm.modules.marketing_backlog import intel as backlog_intel
from gtm.modules.sourcing.models import StudioRunRecord

BUILDERS = {
    **dict.fromkeys(content_agent.SLOTS.values(), content_agent),
    publish_studio.SLOT: publish_studio,
    backlog_intel.SLOT: backlog_intel,
    review_ask_slot.SLOT: review_ask_slot,
}

FINISH = {
    **dict.fromkeys(content_agent.SLOTS.values(), content_agent.finish),
    publish_studio.SLOT: publish_studio.finish,
    backlog_intel.SLOT: backlog_intel.finish,
    review_ask_slot.SLOT: review_ask_slot.finish,
}


async def refuse_start(session: AsyncSession, studio: StudioRunRecord, now: datetime) -> bool:
    """True when the new-flow agent spend cap refused this run (it is then settled as failed, shown as Needs attention, and nothing reaches Studio). Only a NAMED agent's run (slot marketing.agent.<name>) is checked here: it does not pass through content_agent.build, which checks every other real call."""
    from gtm.modules.content_sequences import agent_spend  # lazy: content_sequences imports sourcing

    return await agent_spend.refuse_named(session, studio, now)
