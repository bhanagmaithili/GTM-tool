"""How many Studio workflows run at once, and easing off when they fail."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import text

from gtm.modules.sourcing import pacing
from gtm.modules.sourcing.models import StudioRunRecord

NOW = datetime(2026, 11, 1, 22, 0)


def add_run(session, status: str, *, slot: str = "prospecting", ended: datetime | None = None, queued: datetime | None = None, is_test: bool = False) -> StudioRunRecord:
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=slot, status=status, is_test=is_test, queued_at=queued or NOW - timedelta(minutes=30), ended_at=ended, request={})
    session.add(run)
    return run


@pytest.fixture
async def wired(db_session):
    await db_session.execute(text("UPDATE studio_job_slots SET kind = 'workflow' WHERE key = 'prospecting'"))
    await db_session.execute(text("UPDATE studio_job_slots SET kind = 'agent' WHERE key = 'outreach_drafter'"))
    await db_session.flush()
    return db_session


async def test_queued_workflows_past_thirteen_wait_oldest_first_and_agent_calls_dont_count(wired):
    for _ in range(10):
        add_run(wired, "running")
    first = [add_run(wired, "queued", queued=NOW - timedelta(minutes=5 - number)) for number in range(5)]
    agent = add_run(wired, "queued", slot="outreach_drafter")
    await wired.flush()
    assert await pacing.hold_over_limit(wired, NOW) == 2
    for run in (*first, agent):
        await wired.refresh(run)
    assert [run.next_attempt_at is None for run in first] == [True, True, True, False, False]
    assert agent.next_attempt_at is None


async def test_three_failures_in_a_row_halve_the_speed_and_a_success_after_them_lifts_it(wired):
    for minutes in (3, 2, 1):
        add_run(wired, "no_result", ended=NOW - timedelta(minutes=minutes))
    await wired.flush()
    assert "last 3" in await pacing.backing_off(wired, NOW)
    for _ in range(11):
        add_run(wired, "running")
    add_run(wired, "queued", queued=NOW - timedelta(minutes=1))
    await wired.flush()
    assert await pacing.hold_over_limit(wired, NOW) == 1
    add_run(wired, "succeeded", ended=NOW)
    await wired.flush()
    assert await pacing.backing_off(wired, NOW) is None


async def test_more_than_a_tenth_failing_in_fifteen_minutes_halves_the_speed_with_enough_runs_to_say_so(wired):
    for minutes in range(1, 10):
        add_run(wired, "succeeded", ended=NOW - timedelta(minutes=minutes))
    add_run(wired, "failed", ended=NOW - timedelta(minutes=10))
    await wired.flush()
    assert await pacing.backing_off(wired, NOW) is None  # 1 of 10 isn't more than a tenth.
    add_run(wired, "no_result", ended=NOW - timedelta(minutes=11))
    await wired.flush()
    assert "2 of 11" in await pacing.backing_off(wired, NOW)


async def test_old_failures_test_runs_and_a_small_sample_dont_count(wired):
    add_run(wired, "failed", ended=NOW - timedelta(minutes=16))
    add_run(wired, "failed", ended=NOW - timedelta(minutes=17))
    add_run(wired, "failed", ended=NOW - timedelta(minutes=18))
    for minutes in (1, 2, 3):
        add_run(wired, "failed", ended=NOW - timedelta(minutes=minutes), is_test=True)
    add_run(wired, "failed", ended=NOW - timedelta(minutes=4))
    add_run(wired, "succeeded", ended=NOW - timedelta(minutes=1))
    await wired.flush()
    assert await pacing.backing_off(wired, NOW) is None


@pytest.mark.parametrize(("when", "inside"), [
    (datetime(2026, 11, 2, 13, 29), False),  # 05:29 PST
    (datetime(2026, 11, 2, 13, 30), True),
    (datetime(2026, 11, 2, 14, 59), True),
    (datetime(2026, 11, 2, 15, 0), False),  # 07:00 PST
])  # fmt: skip
def test_the_deal_watch_window_is_on_the_pacific_clock(when, inside):
    assert pacing.in_deal_watch_window(when) is inside


async def test_start_queued_starts_what_has_room_between_ticks(wired, monkeypatch):
    from gtm.modules.sourcing import runs, starts

    begun: list = []

    async def fake_start(session, run, client, now) -> None:
        begun.append(run.id)
        run.status = "running"

    monkeypatch.setattr(runs, "studio_client", lambda: object())
    monkeypatch.setattr(runs, "_start", fake_start)
    for _ in range(12):
        add_run(wired, "running")
    oldest = add_run(wired, "queued", queued=NOW - timedelta(minutes=2))
    add_run(wired, "queued", queued=NOW - timedelta(minutes=1))
    await wired.flush()
    assert await starts.start_queued(wired, NOW) == 1
    assert begun == [oldest.id]
