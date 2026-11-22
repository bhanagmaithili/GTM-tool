"""Write it myself: a person takes a slot that is still To plan or In queue and writes the piece by hand, with NO drafter. The slot becomes started (triggered) and gets an empty draft piece owned by the person; no agent is named, queued, called or paid for, and the daily sweep never starts one (the run has its piece and no agent state: "a person drafts it"). Nothing is posted or sent."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent
from gtm.modules.content_plan import flag, slots
from gtm.modules.content_plan.schemas import SlotItem
from gtm.modules.content_sequences import agent, run_template
from gtm.modules.content_sequences.run_seq import seq_of
from gtm.platform.errors import Conflict, Unprocessable

NOTE = "Written by hand: no agent draft was asked for."


async def write(session: AsyncSession, run_id: uuid.UUID, user_id: uuid.UUID, today: date, now: datetime) -> SlotItem:
    run, seq = await slots.get(session, run_id)
    if run.sequence_id is not None or flag.norm(run.channel_key) not in await flag.channels_on(session):
        raise Unprocessable("Write it myself is only for a slot of a channel on the new flow.")
    if run.piece_id is not None or run.slot_state not in ("to_plan", "in_queue"):
        raise Conflict("This slot has already started.")
    pseudo = await seq_of(session, run)
    if pseudo is None:
        raise Unprocessable("This channel has no saved setup to make a piece from yet.")
    brief = slots.brief_of(run)
    run.slot_state, run.theme, run.notes, run.period_start = "triggered", (brief.topic or "").strip(), slots._notes(brief), today
    await slots.repair_steps(session, run)
    await slots.retime(session, run, await slots.holidays(session))
    steps = (await run_template.of_run(session, run)).steps
    drafter = next((st.user_id for st in steps if st.kind in ("agent", "draft") and st.user_id), None) or pseudo.owner_id or user_id  # the person on the draft step, else the channel's owner: never the one who pressed (an admin, or View as)
    piece = await agent.ensure_piece(session, pseudo, run, drafter, now)  # that person is its author and owner
    run.agent_state, run.agent_message = None, NOTE
    session.add(PieceEvent(piece_id=piece.id, kind="comment", by_id=user_id, body=NOTE, created_at=now))
    await session.flush()
    return await slots.one(session, run_id)
