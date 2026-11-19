"""A LinkedIn step done by hand: it stays waiting beside the campaign until its task is done, and a later message waits for the acceptance, then becomes a task too."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select, text

from gtm.modules.linkedin_send import events
from gtm.modules.sequences import engine, views
from gtm.modules.sequences.models import RunRecord
from tests.gtm.test_gtm_outreach import call_step, company_for, connect_step, email_step, enrolled, message_step, now, person, rep_actor, sequence_with


async def test_a_manual_linkedin_step_stays_waiting_until_its_task_is_done_and_later_ones_become_tasks_too(db_session):
    rep = await rep_actor(db_session)
    await db_session.execute(text("UPDATE linkedin_send_rep SET enabled = false WHERE user_id = :id"), {"id": rep.user_id})
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana", phone="+1 415 555 0100")  # a call step needs a number to dial (R3.3, 20 Nov 2026)
    # The shape of Beacon 19-day: connect, email, call, then a message only if they've accepted.
    sequence = await sequence_with(db_session, rep, [connect_step(), email_step(), call_step(1), message_step(1, condition="linkedin_connected"), email_step(2)])
    enrollment = await enrolled(db_session, rep, sequence, contact)

    async def run_at(number: int) -> RunRecord:
        return await db_session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.step_number == number))

    async def step_counts(number: int) -> tuple[int, int, int, int]:
        step = next(item for item in (await views.results(db_session, rep, sequence)).steps if item.number == number)
        return step.reached, step.done, step.waiting, step.skipped

    async def task_at(number: int) -> Any:
        run = await run_at(number)
        return (await db_session.execute(text("SELECT id, status FROM tasks WHERE enrollment_id = :e AND step_id = :s"), {"e": enrollment.id, "s": run.step_id})).one()

    # Waiting, as a task, though the campaign has already moved on to the email.
    assert await step_counts(1) == (1, 0, 1, 0)
    assert (await step_counts(2))[2] == 1
    first = next(item for item in (await views.enrollment_view(db_session, enrollment)).runs if item.number == 1)
    assert (first.status, first.task_id, first.done_at) == ("waiting", (await task_at(1)).id, None)

    # Further on, the message waits for the request this campaign still has to send (14 Nov 2026): no task yet, and it doesn't hold the email after it.
    await engine.advance(db_session, await run_at(2), status="sent", at=now())
    assert await engine.complete_task(db_session, (await task_at(3)).id)
    fourth = await run_at(4)
    assert (fourth.kind, fourth.status, fourth.outcome, fourth.task_id) == ("linkedin", "skipped", "waiting_accept", None)
    assert (await step_counts(4)) == (1, 0, 1, 0)
    assert (await run_at(5)).status == "waiting" and enrollment.current_step == 5

    # Doing the invite counts it as done and leaves the campaign where it is. The message still waits: sent isn't accepted.
    assert await engine.complete_task(db_session, (await task_at(1)).id)
    assert await step_counts(1) == (1, 1, 0, 0)
    assert enrollment.current_step == 5
    assert (await run_at(4)).outcome == "waiting_accept"

    # They accept, logged by hand: the message is a task now, not a skip.
    assert await events.accepted_by_hand(db_session, contact, now()) == 1
    fourth = await run_at(4)
    assert (fourth.status, fourth.outcome) == ("skipped", "manual_task")
    assert (await task_at(4)).status == "open" and (await step_counts(4)) == (1, 0, 1, 0)
    assert (await views.results(db_session, rep, sequence)).manual_touches >= 1

    # Dismissing the task is what skips it. Runs from before they kept their task's id read the same.
    await db_session.execute(text("UPDATE tasks SET status = 'dismissed' WHERE id = :id"), {"id": (await task_at(4)).id})
    await db_session.execute(text("UPDATE sequence_step_runs SET task_id = NULL WHERE enrollment_id = :e"), {"e": enrollment.id})
    await db_session.flush()
    db_session.expire_all()
    assert await step_counts(4) == (1, 0, 0, 1)
    assert await step_counts(1) == (1, 1, 0, 0)
