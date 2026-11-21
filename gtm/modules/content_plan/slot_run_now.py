"""An admin's "Run now" on one new-flow slot (a test): trigger it at once, whatever its dates, through the SAME functions trigger-on-save uses (slots._start_slot, slots._begin_draft). Nothing here sends or posts."""
from __future__ import annotations

import uuid
from datetime import date

from gtm.modules.content_plan import flag, slots
from gtm.modules.content_plan.schemas import SlotItem
from gtm.modules.content_sequences import agent, run_steps
from gtm.platform.errors import Conflict, Unprocessable
from sqlalchemy.ext.asyncio import AsyncSession


RUN_NOW_NO_TOPIC = "Write the topic in the brief first: the agent drafts from it."


async def run_now(session: AsyncSession, run_id: uuid.UUID, today: date) -> tuple[SlotItem, str]:
    """An admin's "Run now" (a test): trigger ONE new-flow slot at once, whatever its dates, and start its draft by the SAME function trigger-on-save uses (_start_slot, then _begin_draft), so every guard stays: no agent named on the
    step is refused ("Pick the agent for this step first."), the in-CRM stub needs no switch and costs nothing, a real Studio agent still needs its switch, its slot and the pay gate. Only a slot of a channel on the new flow."""
    from gtm.modules.content_sequences import agent_binding  # lazy: agent imports the slot code's neighbours
    from gtm.modules.content_sequences.run_seq import seq_of  # lazy: keeps the worker's import order

    run, seq = await slots.get(session, run_id)
    if run.sequence_id is not None or flag.norm(run.channel_key) not in await flag.channels_on(session):
        raise Unprocessable("Run now is only for a slot of a channel on the new flow.")
    if run.slot_state == "triggered":  # a started slot is run again only when its draft never made a piece and is not running: Running with no agent state, waiting, or Needs attention
        if run.piece_id is not None or run.agent_state in ("drafted", "packaged"):
            raise Conflict("This slot already has its piece.")
        if run.agent_state in ("queued", "package_queued"):
            raise Conflict("The agent is drafting this slot now.")
    if not (slots.brief_of(run).topic or "").strip():
        raise Unprocessable(RUN_NOW_NO_TOPIC)
    pseudo = await seq_of(session, run)
    steps = await run_steps.steps_for(session, pseudo.id, run) if pseudo is not None else []
    if agent.agent_step(steps) is not None and (bound := await agent_binding.resolve(session, pseudo, run)) is not None and bound.refusal:
        raise Unprocessable(bound.refusal)  # no agent named on the step: refused before anything starts
    if run.slot_state == "triggered" and run.agent_state in ("needs_attention", "failed", "package_failed"):
        run.agent_state, run.agent_message = None, None  # a restart clears the old reason: _start_slot sets it waiting and starts the draft again
    await slots._start_slot(session, run, seq, today, force=True)  # the same function trigger-on-save uses; it starts the draft itself (or puts the slot in Needs attention with the reason)
    await session.flush()
    state = run.agent_state
    message = (run.agent_message or "Needs attention.") if state in ("needs_attention", "failed") else ("Started: the draft is on its way." if state not in (None, "waiting") else "Started. The draft begins as soon as its agent can run (see the slot's note).")
    return await slots.one(session, run.id), message
