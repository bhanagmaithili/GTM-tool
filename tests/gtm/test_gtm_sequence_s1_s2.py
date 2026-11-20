"""S1: a step the pipeline did closes the person's task, for new work. S2: one run per sequence per period, even when the start date or the channel's target changes after a run exists."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import func, select, text

from gtm.modules.content_sequences import runner, service
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.tasks.repo import tasks
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_user


def _cadence(rhythm, start=date(2026, 11, 17), days=None):
    return Sequence(id=uuid.uuid4(), name="s", rhythm=rhythm, interval_days=days, start_date=start, status="approved")


def test_a_period_is_new_only_past_the_newest_runs_own_period():
    monthly, weekly, once = _cadence("monthly"), _cadence("weekly"), _cadence("once")
    assert service.period_is_new(monthly, None, date(2026, 11, 17))
    assert not service.period_is_new(monthly, date(2026, 11, 17), date(2026, 11, 18))  # the Comparison pages case: Nov 17 then Nov 18
    assert not service.period_is_new(monthly, date(2026, 11, 17), date(2026, 11, 17))
    assert not service.period_is_new(monthly, date(2026, 11, 17), date(2026, 12, 16))
    assert service.period_is_new(monthly, date(2026, 11, 17), date(2026, 12, 17))
    assert service.period_is_new(weekly, date(2026, 11, 16), date(2026, 11, 23)) and not service.period_is_new(weekly, date(2026, 11, 16), date(2026, 11, 22))
    assert not service.period_is_new(once, date(2026, 11, 17), date(2026, 12, 1))  # once means one run
    assert service.period_is_new(_cadence("monthly", date(2026, 1, 31)), date(2026, 2, 28), date(2026, 3, 31))  # a clamped month still moves on


async def _made(session, rhythm="monthly"):
    owner = await make_user(session, role="marketing")
    seq = Sequence(id=uuid.uuid4(), name="Comparison pages", channel="Comparison pages", piece_kind="comparison_page", owner_id=owner, approver_id=owner, status="approved", rhythm=rhythm, start_date=date(2026, 11, 17))
    session.add(seq)
    await session.flush()
    return seq


async def _runs(session, seq):
    return (await session.scalar(select(func.count()).select_from(Run).where(Run.sequence_id == seq.id))) or 0


async def test_a_second_sweep_after_the_start_date_moved_makes_no_second_run(db_session):
    seq = await _made(db_session)
    now = utc_now_naive()
    assert await runner._make_run(db_session, seq, date(2026, 11, 17), now) is True
    seq.start_date = date(2026, 11, 18)  # someone edited the start date, or the channel's target changed the dates
    assert await runner._make_run(db_session, seq, date(2026, 11, 18), now) is False
    assert await _runs(db_session, seq) == 1
    assert await runner._make_run(db_session, seq, date(2026, 12, 18), now) is True  # the next real period still runs
    assert await _runs(db_session, seq) == 2


async def test_the_theme_task_closes_when_the_pipeline_drafted_with_it_and_stays_open_when_there_was_no_theme(db_session):
    seq = await _made(db_session, "weekly")
    now = utc_now_naive()
    theme = Step(id=uuid.uuid4(), sequence_id=seq.id, position=1, kind="theme_request")
    draft = Step(id=uuid.uuid4(), sequence_id=seq.id, position=2, kind="agent", agent="pipeline")
    db_session.add_all([theme, draft])
    await db_session.flush()
    run = Run(id=uuid.uuid4(), sequence_id=seq.id, period_start=date(2026, 11, 16), theme="Why SOC 2 matters", agent_state="drafted", created_at=now)
    bare = Run(id=uuid.uuid4(), sequence_id=seq.id, period_start=date(2026, 11, 23), theme=None, agent_state="drafted", created_at=now)
    db_session.add_all([run, bare])
    await db_session.flush()
    for r in (run, bare):
        await service.make_step_task(db_session, seq, r, theme, r.period_start, now)

    async def open_for(r):
        return await db_session.scalar(select(func.count()).select_from(tasks).where(tasks.c.system_key == service.task_key(r.id, theme.id), tasks.c.status == "open"))

    assert await service.close_pipeline_done(db_session, bare, [theme, draft], now) == 0 and await open_for(bare) == 1  # no theme was used: the person's task stays
    assert await service.close_pipeline_done(db_session, run, [theme, draft], now) == 1 and await open_for(run) == 0
    assert await service.close_pipeline_done(db_session, run, [theme, draft], now) == 0  # once
    await db_session.execute(text("SELECT 1"))
