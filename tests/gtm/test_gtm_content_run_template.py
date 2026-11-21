"""Slice 2 (a): the run-to-template resolver changes nothing for any existing run, and a run with no sequence gets no sequence and no error."""
from __future__ import annotations

import uuid
from datetime import date

from gtm.modules.content_sequences import run_steps, run_template, service
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step

OWNER = uuid.uuid4()


async def _made(session, own_copy: bool):
    seq = Sequence(id=uuid.uuid4(), name="Blog", piece_kind="blog_article", owner_id=None, status="approved", rhythm="weekly", start_date=date(2026, 11, 16))
    session.add(seq)
    await session.flush()
    steps = [Step(id=uuid.uuid4(), sequence_id=seq.id, position=i, kind=k, offset_days=i) for i, k in enumerate(["theme_request", "agent", "approve", "publish"])]
    session.add_all(steps)
    run = Run(id=uuid.uuid4(), sequence_id=seq.id, period_start=date(2026, 11, 18))
    session.add(run)
    await session.flush()
    if own_copy:
        await run_steps.snapshot(session, run, steps)
    return seq, steps, run


async def test_an_old_run_resolves_to_the_same_sequence_and_the_same_steps_as_before(db_session):
    seq, steps, run = await _made(db_session, own_copy=False)
    got = await run_template.of_run(db_session, run)
    assert got.seq is await db_session.get(Sequence, run.sequence_id) and got.seq.id == seq.id
    before = await run_steps.steps_for(db_session, run.sequence_id, run)
    assert [s.id for s in got.steps] == [s.id for s in before] == [s.id for s in await service.steps_of(db_session, seq.id)]


async def test_a_new_flow_run_with_its_own_copy_resolves_to_that_copy(db_session):
    seq, steps, run = await _made(db_session, own_copy=True)
    got = await run_template.of_run(db_session, run)
    assert got.seq.id == seq.id
    assert [(s.kind, s.position) for s in got.steps] == [(s.kind, s.position) for s in await run_steps.steps_for(db_session, seq.id, run)]


async def test_a_run_with_no_sequence_gets_no_sequence_and_no_error(db_session):
    run = Run(id=uuid.uuid4(), sequence_id=None, period_start=date(2026, 11, 18))  # not saved: the column is still NOT NULL today
    got = await run_template.of_run(db_session, run)
    assert got.seq is None and got.steps == []
