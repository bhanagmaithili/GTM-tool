"""Heads-ups before MoltSets or Exa runs dry, and when runs keep finding nothing (M2 ask 7): off by default, once a day, never blocks, never raises."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select

from gtm.modules.enrichment import alerts, api, providers
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import NotificationSendRecord
from gtm.modules.sourcing.models import StudioRunRecord

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 11, 15, 12, 0)


def run(slot: str = "prospecting", *, status: str = "succeeded", minutes: int = 0, usage: dict[str, Any] | None = None, counts: dict[str, Any] | None = None, **columns: Any) -> StudioRunRecord:
    ended = NOW - timedelta(minutes=minutes)
    return StudioRunRecord(id=uuid.uuid4(), job_slot=slot, workflow_id="wf", status=status, section="sales", is_test=False, queued_at=ended, started_at=ended, ended_at=ended, counts=counts or {}, skipped=[], request={}, usage=usage, **columns)


async def setup(session, *, on: bool = True, **levels: Any) -> None:
    settings = await notification_settings.load(session)
    settings.sales_reviewers = ["annie@beacon.li"]
    await providers.save_settings(session, providers.DEFAULT_ORDER, 10, 1000, ["john@beacon.li"], None, NOW, alerts={alerts.ON_KEY: on, **levels})
    await session.commit()


async def mails(session, kind: str) -> list[NotificationSendRecord]:
    return list((await session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.dedupe_key.like(f"provider:{kind}:%")))).all())


async def test_everything_is_off_until_the_switch_is_turned_on(db_session):
    await setup(db_session, on=False)
    db_session.add_all([run(usage={"phone_tokens_left": 12}, minutes=1), *[run(status="failed", minutes=10 + i) for i in range(6)]])
    await db_session.commit()
    assert await alerts.check(db_session, NOW) == 0
    assert not await mails(db_session, "low") and not await mails(db_session, "nosuccess")
    assert (await api._view(db_session)).provider_alerts_on is False


async def test_a_low_moltsets_balance_is_told_once_a_day_and_only_between_the_floor_and_the_level(db_session):
    await setup(db_session)
    db_session.add(run(usage={"phone_tokens_left": 25}))
    await db_session.commit()
    assert await alerts.check(db_session, NOW) >= 1
    assert await alerts.check(db_session, NOW) == 0  # the same day: once
    sent = await mails(db_session, "low")
    assert len(sent) >= 1 and "25 phone tokens" in (sent[0].subject + sent[0].body) and sent[0].dedupe_key == "provider:low:2026-11-15:moltsets"
    assert await alerts.check(db_session, NOW + timedelta(hours=13)) >= 1  # the next day, the count still fresh: told again


async def test_a_balance_at_the_floor_or_well_above_the_level_says_nothing_and_the_level_is_the_admins_to_set(db_session):
    await setup(db_session)
    db_session.add(run(usage={"phone_tokens_left": 10}))  # at the floor: the failure mail's business, not this heads-up
    await db_session.commit()
    assert await alerts.check(db_session, NOW) == 0
    db_session.add(run(usage={"phone_tokens_left": 31}, minutes=-1))  # 3 x the floor is 30
    await db_session.commit()
    assert await alerts.check(db_session, NOW) == 0
    await setup(db_session, moltsets_low_at=50)
    assert await alerts.check(db_session, NOW) >= 1


async def test_exa_is_told_only_when_studio_reports_credits_and_nothing_happens_when_it_never_does(db_session):
    await setup(db_session)
    db_session.add(run(usage={"moltsets_calls": 1}))
    await db_session.commit()
    assert await alerts.check(db_session, NOW) == 0 and not await mails(db_session, "low")
    db_session.add(run(usage={"exa_credits_left": 40}, minutes=-1))
    await db_session.commit()
    assert await alerts.check(db_session, NOW) >= 1 and await alerts.check(db_session, NOW) == 0
    assert {row.dedupe_key for row in await mails(db_session, "low")} == set(["provider:low:2026-11-15:exa"])


async def test_no_success_needs_the_whole_streak_of_n_finished_runs(db_session):
    await setup(db_session, no_success_runs=3)
    nothing = {"created": 0, "updated": 0, "kept": 0, "to_review": 0}
    db_session.add_all([run(status="failed", minutes=1), run(counts=nothing, minutes=2)])
    await db_session.commit()
    assert await alerts.check(db_session, NOW) == 0  # two runs are not three
    db_session.add(run(counts={**nothing, "created": 2}, minutes=3))  # one that found people breaks the streak
    await db_session.commit()
    assert await alerts.check(db_session, NOW) == 0
    db_session.add_all([run(status="failed", minutes=-1), run(counts=nothing, minutes=-2), run(status="running", minutes=-3)])  # newest three finished: all nothing; a running one doesn't count
    await db_session.commit()
    assert await alerts.check(db_session, NOW + timedelta(minutes=5)) >= 1
    assert await alerts.check(db_session, NOW + timedelta(minutes=5)) == 0
    assert {row.dedupe_key for row in await mails(db_session, "nosuccess")} == set(["provider:nosuccess:2026-11-15:moltsets"])


async def test_a_run_whose_result_cannot_be_read_does_not_count_as_nothing(db_session):
    await setup(db_session, no_success_runs=2)
    db_session.add_all([run(status="failed", minutes=1), run(minutes=2)])  # a succeeded run with no counts says nothing either way
    await db_session.commit()
    assert await alerts.check(db_session, NOW) == 0


async def test_exa_no_success_reads_the_location_job_and_a_failed_lookup_counts(db_session):
    await setup(db_session, no_success_runs=2)
    db_session.add_all([run("marketing.location", status="failed", minutes=1), run("marketing.location", status="failed", minutes=2)])
    await db_session.commit()
    assert await alerts.check(db_session, NOW) >= 1
    assert {row.dedupe_key for row in await mails(db_session, "nosuccess")} >= {"provider:nosuccess:2026-11-15:exa"}


async def test_an_error_inside_the_check_never_reaches_the_tick(db_session, monkeypatch):
    await setup(db_session)
    db_session.add(run(usage={"phone_tokens_left": 20}))
    await db_session.commit()

    async def boom(*_args: Any, **_kwargs: Any) -> int:
        raise RuntimeError("mail is down")

    monkeypatch.setattr(alerts.notification_events, "provider_problem", boom)
    assert await alerts.check(db_session, NOW) == 0  # swallowed
    monkeypatch.undo()
    assert await alerts.check(db_session, NOW) >= 1  # and the session still works


async def test_the_settings_api_shows_the_switch_and_levels_and_a_save_that_leaves_them_out_keeps_them(db_session):
    view = await api._view(db_session)
    assert (view.provider_alerts_on, view.moltsets_low_at, view.exa_low_at, view.no_success_runs, view.exa_credits_left) == (False, 30, 50, 5, None)
    await setup(db_session, moltsets_low_at=40, exa_low_at=7, no_success_runs=4)
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, ["x@beacon.li"], None, NOW)  # leaves them out
    view = await api._view(db_session)
    assert (view.provider_alerts_on, view.moltsets_low_at, view.exa_low_at, view.no_success_runs) == (True, 40, 7, 4)
    with pytest.raises(Exception, match="at least 1"):
        await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, alerts={alerts.RUNS_KEY: 0})
