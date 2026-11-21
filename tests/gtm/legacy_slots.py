"""Test-only: slot runs hung on an approved sequence, the shape the slot readers (brief, move date, trigger) still read.

``slots.create_ahead`` no longer makes these (clean flow: a new-flow channel's slots come only from its own template), so the tests of those readers build their slots here."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy.dialects.postgresql import insert

from gtm.modules.content_plan import flag, output_goal, schedule, slots
from gtm.modules.content_sequences import run_steps, service
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence


async def make(session, seq: Sequence, today: date, now: datetime) -> int:
    row = await flag.channel_of(session, seq.channel)
    goal = output_goal.of_channel(row)
    hols = await slots.holidays(session)
    skip = hols if goal.skip_holidays else frozenset()
    made = 0
    for day in schedule.slot_dates(goal, today, skip):
        start = schedule.shift_working(day, -3, skip)  # the old fixed lead time, kept here for the legacy helper only
        won = await session.execute(insert(Run).values(id=uuid.uuid4(), sequence_id=seq.id, period_start=start, slot_state="to_plan", publish_on=day, brief={"planned_on": day.isoformat()}, created_at=now)
                                    .on_conflict_do_nothing(constraint="uq_content_run_period").returning(Run.id))  # fmt: skip
        slot_id = won.scalar_one_or_none()
        if slot_id is not None:
            made += 1
            await run_steps.snapshot(session, await session.get(Run, slot_id), await service.steps_of(session, seq.id))
    return made
