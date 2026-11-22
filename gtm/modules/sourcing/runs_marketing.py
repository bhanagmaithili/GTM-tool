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
from gtm.modules.content_sequences import agent_binding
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


# S3: a Studio agent is a job slot named marketing.agent.<anything>, configured in the CRM (Settings, Agents and workflows): NO agent name is in code. Any such key is built and finished by the content agent code, which
# chooses what to send by the STAGE (draft, recheck, package), not by the agent. The in-CRM stub has no slot. Whether the slot is ready is checked where the run starts (slot.ready), and the spend cap sits in front (refuse_start).
def is_named(slot_key: str) -> bool:
    return slot_key.startswith(agent_binding.SLOT_PREFIX) and slot_key != agent_binding.STUB_SLOT


def builders_for(slot_key: str) -> dict:
    """BUILDERS plus the generic entry for a named agent's slot (runs.py reads this instead of BUILDERS)."""
    return {**BUILDERS, slot_key: content_agent} if is_named(slot_key) else BUILDERS


def finishers_for(slot_key: str) -> dict:
    return {**FINISH, slot_key: content_agent.finish} if is_named(slot_key) else FINISH


async def refuse_start(session: AsyncSession, studio: StudioRunRecord, now: datetime) -> bool:
    """True when the new-flow agent spend cap refused this run (it is then settled as failed, shown as Needs attention, and nothing reaches Studio). Only a NAMED agent's run (slot marketing.agent.<name>) is checked here: it does not pass through content_agent.build, which checks every other real call."""
    from gtm.modules.content_sequences import agent_spend  # lazy: content_sequences imports sourcing

    return await agent_spend.refuse_named(session, studio, now)


def reopen_late(studio: StudioRunRecord, status: str) -> bool:
    """A late success for a content-agent run the sweeper already closed is let in again, so the draft is kept (late_result.py)."""
    from gtm.modules.content_sequences import late_result  # lazy: content_sequences imports sourcing

    return late_result.reopen(studio, status)


async def note_late(session: AsyncSession, studio: StudioRunRecord, gave_up: datetime | None, now: datetime) -> None:
    from gtm.modules.content_sequences import late_result

    await late_result.note(session, studio, gave_up, now)
