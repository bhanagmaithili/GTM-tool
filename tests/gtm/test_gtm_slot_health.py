"""A Studio job whose last runs all failed is told once, and a failing tick step no longer stops the rest (health check, 10 Nov)."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select

from app.tasks import sourcing as sourcing_task
from gtm.modules.intent import watchlist
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import NotificationSendRecord
from gtm.modules.sourcing import runs, slot_health
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.tick_steps import TickStepsFailed
from tests.gtm.sourcing_helpers import NOW, FakeStudio

pytestmark = pytest.mark.asyncio


def ended(slot: str, status: str, minutes_ago: int, *, error: str | None = None, is_test: bool = False) -> StudioRunRecord:
    when = NOW - timedelta(minutes=minutes_ago)
    return StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot, workflow_id="wf", status=status, section="sales", motion=None, is_test=is_test, target_qualified=1, max_researched=1, max_rounds=1,
        queued_at=when - timedelta(minutes=5), started_at=when - timedelta(minutes=4), ended_at=when, error=error, counts={}, skipped=[],
    )  # fmt: skip


async def hear(session) -> list[NotificationSendRecord]:
    return list((await session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "run.problem").order_by(NotificationSendRecord.created_at))).all())


async def told(session, *people: str) -> None:
    settings = await notification_settings.load(session)
    settings.sales_reviewers = list(people)
    await session.flush()


async def test_three_failures_in_a_row_are_told_once_naming_the_slot_the_count_and_the_last_error(db_session):
    await told(db_session, "annie@beacon.li")
    db_session.add_all([
        ended("sourcing.research", "no_result", 300, error="No result within 180 minutes."), ended("sourcing.research", "no_result", 200, error="No result within 180 minutes."),
        ended("sourcing.research", "failed", 100, error="No result within 180 minutes."),
    ])  # fmt: skip
    await db_session.commit()

    assert await slot_health.check(db_session, NOW) == 1
    sent = await hear(db_session)
    assert [row.recipients for row in sent] == [["annie@beacon.li"]]
    assert "sourcing.research" in sent[0].subject + sent[0].body and "3 runs" in sent[0].body and "No result within 180 minutes." in sent[0].body

    # Looked at again, and with a fourth failure on the same streak, it says nothing more.
    assert await slot_health.check(db_session, NOW) == 0
    db_session.add(ended("sourcing.research", "no_result", 10, error="No result within 180 minutes."))
    await db_session.commit()
    assert await slot_health.check(db_session, NOW) == 0
    assert len(await hear(db_session)) == 1


async def test_two_failures_a_test_run_a_success_or_an_idle_slot_tell_nobody_and_a_new_streak_after_a_success_is_told_again(db_session):
    await told(db_session, "annie@beacon.li")
    db_session.add_all([
        ended("intent.tracking", "no_result", 30), ended("intent.tracking", "no_result", 20),  # two only
        ended("deal_cycle", "failed", 50), ended("deal_cycle", "succeeded", 40), ended("deal_cycle", "failed", 30), ended("deal_cycle", "failed", 20),  # a success between
        *[ended("prospecting", "failed", 60 + index, is_test=True) for index in range(4)],  # test runs don't count
        *[StudioRunRecord(**{**{c.name: getattr(row, c.name) for c in row.__table__.columns}, "id": uuid.uuid4(), "job_slot": "events.participation", "ended_at": NOW - timedelta(days=9, minutes=index)}) for index, row in enumerate([ended("x", "failed", 0)] * 3)],  # idle for over a week
    ])  # fmt: skip
    await db_session.commit()
    assert await slot_health.check(db_session, NOW) == 0

    # deal_cycle's third failure after its success starts a streak of three: told, and only for that streak.
    db_session.add(ended("deal_cycle", "failed", 10))
    await db_session.commit()
    assert await slot_health.check(db_session, NOW) == 1
    # A success ends it; three more failures are a new streak with its own alert.
    db_session.add_all([ended("deal_cycle", "succeeded", 5), ended("deal_cycle", "failed", 4), ended("deal_cycle", "failed", 3), ended("deal_cycle", "no_result", 2)])
    await db_session.commit()
    assert await slot_health.check(db_session, NOW) == 1
    assert len(await hear(db_session)) == 2


async def test_a_failing_tick_step_is_named_and_the_rest_still_start_and_time_runs(db_session, monkeypatch, caplog):
    async def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("the watch list is broken")

    monkeypatch.setattr(watchlist, "reconcile", broken)
    studio = FakeStudio()
    queued = await runs.queue_run(db_session, "M1")

    with caplog.at_level(logging.ERROR):
        result = await runs.tick(db_session, studio, NOW)

    assert result["failed_steps"] == ["intent watch list"] and result["started"] == 1
    assert "sourcing tick: step intent watch list failed" in caplog.text
    await db_session.refresh(queued)
    assert queued.status == "running"
    # A silent run is still timed out the same minute a step before it fails.
    later = await runs.tick(db_session, studio, NOW + timedelta(minutes=181))
    await db_session.refresh(queued)
    assert (later["checked"], queued.status) == (1, "no_result") and later["failed_steps"] == ["intent watch list"]


async def test_the_task_does_every_step_then_fails_so_a_step_that_never_works_stays_visible(db_session, monkeypatch):
    calls: list[str] = []

    async def broken_sync(session: Any) -> int:
        calls.append("assignments")
        raise RuntimeError("one bad assignment")

    async def sdr_sync(session: Any) -> int:
        calls.append("sdr")
        return 0

    monkeypatch.setattr(sourcing_task, "sync_assignments", broken_sync)
    monkeypatch.setattr(sourcing_task, "sync_sdr_assignments", sdr_sync)

    from app import database

    class Session:
        async def __aenter__(self) -> Any:
            return db_session

        async def __aexit__(self, *exc: Any) -> None:
            return None

    monkeypatch.setattr(database, "task_session", lambda: Session())
    with pytest.raises(TickStepsFailed) as failed:
        await sourcing_task._tick()

    assert failed.value.names == ["assignments"] and calls == ["assignments", "sdr"]
