"""E46-4: the daily readiness check in an event's last three weeks: one report a day, one task per gap for the owner (switch on), nothing outside the window."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, text

from gtm.modules.events import config, readiness
from gtm.modules.events.readiness_models import EventReadinessReportRecord
from gtm.modules.outreach.system_tasks import tasks as task_table
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_foundation import NOW, new_event

DAY = datetime(2026, 11, 20, 4, 0)  # 09:30 in India, the same date there


async def booked(session, owner, days_ahead: int, status: str = "Confirmed"):
    event = await new_event(
        session,
        owner,
        date_start=(DAY + timedelta(days=days_ahead)).date(),
        date_end=(DAY + timedelta(days=days_ahead + 2)).date(),
        owner_id=owner,
        name=f"Example Summit {days_ahead} {status} {uuid.uuid4().hex[:6]}",  # a name and year are unique per event
    )
    event.status = status
    await session.flush()
    return event


async def test_a_report_is_made_once_a_day_only_in_the_last_three_weeks_for_an_approved_event(db_session):
    owner = await make_user(db_session, role="admin")
    inside = await booked(db_session, owner, 10)
    far = await booked(db_session, owner, 40)
    early = await booked(db_session, owner, 10, status="Proposed")
    first = await readiness.run_for(db_session, inside, DAY)
    assert first is not None and first.days_to_go == 10 and not first.ready
    assert {g["key"] for g in first.gaps} >= {"no_travellers", "no_meetings"}
    again = await readiness.run_for(db_session, inside, DAY + timedelta(hours=2))
    assert again.id == first.id  # the same day: nothing new
    assert (
        await readiness.run_for(db_session, far, DAY) is None
        and await readiness.run_for(db_session, early, DAY) is None
    )
    assert (await readiness.run_for(db_session, inside, DAY + timedelta(days=1))).id != first.id
    assert (
        len(
            (
                await db_session.scalars(
                    select(EventReadinessReportRecord).where(EventReadinessReportRecord.event_id == inside.id)
                )
            ).all()
        )
        == 2
    )
    assert (await readiness.view(db_session, inside.id)).day == (DAY + timedelta(days=1)).date()


async def test_gaps_become_one_task_each_for_the_owner_only_while_the_switch_is_on_and_close_with_the_gap(db_session):
    owner = await make_user(db_session, role="admin")
    event = await booked(db_session, owner, 10)
    await readiness.run_for(db_session, event, DAY)
    assert (
        await db_session.execute(select(task_table.c.id).where(task_table.c.system_key.like("event_readiness:%")))
    ).all() == []  # switch off: report only
    await config.save(db_session, owner, approval_chain=None, tasks_enabled=True, now=NOW)
    await db_session.execute(text("DELETE FROM event_readiness_reports"))
    report = await readiness.run_for(db_session, event, DAY + timedelta(days=1))
    rows = (
        await db_session.execute(
            select(task_table.c.system_key, task_table.c.status, task_table.c.assigned_to_id).where(
                task_table.c.system_key.like("event_readiness:%")
            )
        )
    ).all()
    assert (
        {r.system_key.rsplit(":", 1)[1] for r in rows} == {g["key"] for g in report.gaps}
        and {r.assigned_to_id for r in rows} == {owner}
        and {r.status for r in rows} == {"open"}
    )
    await db_session.execute(text("UPDATE tasks SET status = 'open' WHERE system_key LIKE 'event_readiness:%'"))
    await readiness._tasks(db_session, event, [], DAY.date(), DAY)  # every gap closed
    assert {
        r.status
        for r in (
            await db_session.execute(
                select(task_table.c.status).where(task_table.c.system_key.like("event_readiness:%%"))
            )
        ).all()
    } == {"completed"}


async def test_the_before_event_audits_start_once_on_the_first_report(db_session, monkeypatch):
    owner = await make_user(db_session, role="admin")
    event = await booked(db_session, owner, 10)
    started = []

    async def fake(session, event=None):
        started.append(event.id if event else None)
        return ["audit.capture"]

    monkeypatch.setattr(readiness, "_start_audits", fake)
    await readiness.run_for(db_session, event, DAY)
    await readiness.run_for(db_session, event, DAY + timedelta(days=1))
    assert started == [event.id]  # the transition into the window only, told which event
