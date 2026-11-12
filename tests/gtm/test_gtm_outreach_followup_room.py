"""A follow-up draft the rep hasn't approved holds room on its due day and for 3 workspace days after (Rakesh, 12 Nov 2026). Past that it stops holding back
new people, the Waiting for room line says so, and one My day task reminds the rep. Nothing is rewritten, skipped or ended."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, text

from gtm.modules.outreach import capacity, overdue_reminder, tick, waiting
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.outreach.system_tasks import tasks
from gtm.modules.sequences import engine, enroll
from gtm.modules.sequences.manage import _store
from gtm.modules.sequences.schemas import EnrollIn
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from tests.gtm.factories import bearer, token_for
from tests.gtm.test_gtm_outreach import company_for, email_step, now, person, rep_actor, sequence_with


async def scene(session, names: tuple[str, ...], *, cap: int = 5) -> tuple[Actor, dict[str, uuid.UUID], dict, datetime]:
    """A rep whose inbox sends ``cap`` a day, with these people in a campaign since ten days ago. Returns the start of today in the workspace too."""
    rep = await rep_actor(session, inboxes=1)
    await _store(session, rep, {"outreach": {"inboxes_per_rep": 1, "inbox_cap": cap}})
    sequence = await sequence_with(session, rep, [email_step()])
    company = await company_for(session, rep)
    people = {name: await person(session, rep, company, name) for name in names}
    await enroll.enroll(session, rep, sequence, EnrollIn(prospect_ids=list(people.values())))
    await session.execute(text("UPDATE enrollments SET status = 'active', enrolled_at = :at WHERE sender_id = :rep"), {"at": now() - timedelta(days=10), "rep": rep.user_id})
    conf = await engine.settings(session)
    start, _end = capacity.day_bounds(conf, now())
    return rep, people, conf, start


async def step(session, contact: uuid.UUID, status: str, due: datetime) -> None:
    await session.execute(text("UPDATE sequence_step_runs SET status = :status, due_at = :due WHERE enrollment_id IN (SELECT id FROM enrollments WHERE contact_id = :contact)"), {"status": status, "due": due, "contact": contact})


async def reminders(session, rep: Actor) -> list:
    return list((await session.execute(select(tasks.c.title, tasks.c.status, tasks.c.workspace, tasks.c.assigned_to_id).where(tasks.c.system_key.like(f"overdue_followups:%:{rep.user_id}")).order_by(tasks.c.created_at, tasks.c.workspace))).all())


async def open_titles(session, rep: Actor) -> list[str]:
    return [row.title for row in await reminders(session, rep) if row.status == "open"]


async def test_a_follow_up_waiting_on_the_rep_holds_room_for_three_days_after_its_due_and_an_approved_one_always_does(db_session):
    rep, people, conf, start = await scene(db_session, ("Today", "Three", "Four", "Sent"))
    await step(db_session, people["Today"], "waiting", start + timedelta(hours=1))
    await step(db_session, people["Three"], "waiting", start - timedelta(days=3))
    await step(db_session, people["Four"], "waiting", start - timedelta(days=4) + timedelta(hours=12))
    await step(db_session, people["Sent"], "scheduled", start - timedelta(days=6))  # approved and on its way: it counts however old

    assert await capacity.day_numbers(db_session, rep.user_id, conf, now()) == (5, 3, 0, None, 1)
    assert await capacity.room_today(db_session, rep.user_id, conf, now()) == 2

    await step(db_session, people["Four"], "waiting", start - timedelta(days=3))  # still inside its three days: it holds room again
    assert await capacity.room_today(db_session, rep.user_id, conf, now()) == 1
    await step(db_session, people["Three"], "waiting", start - timedelta(days=30))
    await step(db_session, people["Four"], "waiting", start - timedelta(days=30))
    assert await capacity.room_today(db_session, rep.user_id, conf, now()) == 3  # room rises as they stop holding it

    # Nothing was changed by counting: both drafts are still waiting, on the day they were due.
    left = (await db_session.execute(text("SELECT status, due_at FROM sequence_step_runs WHERE enrollment_id IN (SELECT id FROM enrollments WHERE contact_id = :c)"), {"c": people["Four"]})).one()
    assert tuple(left) == ("waiting", start - timedelta(days=30))


async def test_a_send_that_failed_and_needs_the_rep_keeps_holding_room_and_is_not_in_the_reminder(db_session):
    rep, people, conf, start = await scene(db_session, ("Failed", "Unapproved"))
    await step(db_session, people["Failed"], "attention", start - timedelta(days=6))  # under Needs you, not Overdue
    await step(db_session, people["Unapproved"], "waiting", start + timedelta(days=5))
    assert (await capacity.day_numbers(db_session, rep.user_id, conf, now()))[1::3] == (1, 0)
    assert await capacity.room_today(db_session, rep.user_id, conf, now()) == 4
    assert await overdue_reminder.sweep(db_session, now()) == 0 and await reminders(db_session, rep) == []

    await step(db_session, people["Unapproved"], "waiting", start - timedelta(days=6))
    assert (await capacity.day_numbers(db_session, rep.user_id, conf, now()))[1::3] == (1, 1)
    assert await overdue_reminder.sweep(db_session, now()) == 1
    assert await open_titles(db_session, rep) == ["1 follow-up is overdue and waiting for your approval"]


async def test_a_paused_campaign_counts_for_nothing_as_before(db_session):
    rep, people, conf, start = await scene(db_session, ("Recent", "Old"))
    await step(db_session, people["Recent"], "waiting", start - timedelta(days=1))
    await step(db_session, people["Old"], "waiting", start - timedelta(days=9))
    assert (await capacity.day_numbers(db_session, rep.user_id, conf, now()))[1::3] == (1, 1)

    await db_session.execute(text("UPDATE enrollments SET status = 'paused' WHERE sender_id = :rep"), {"rep": rep.user_id})

    assert (await capacity.day_numbers(db_session, rep.user_id, conf, now()))[1::3] == (0, 0)
    assert await capacity.room_today(db_session, rep.user_id, conf, now()) == 5
    assert await overdue_reminder.sweep(db_session, now()) == 0 and await reminders(db_session, rep) == []


async def test_the_waiting_line_says_how_many_overdue_follow_ups_no_longer_hold_room_in_each_of_its_shapes(db_session):
    rep, people, conf, start = await scene(db_session, ("Due", "Old", "Older"))
    await step(db_session, people["Due"], "waiting", start + timedelta(hours=1))
    await step(db_session, people["Old"], "waiting", start + timedelta(hours=2))
    await step(db_session, people["Older"], "waiting", start + timedelta(hours=3))
    summary = await waiting.summarise(db_session, rep.user_id, conf, now(), 4)
    assert "no longer hold" not in summary.note and summary.no_longer_holding == 0  # none are that old: nothing is said

    await step(db_session, people["Old"], "waiting", start - timedelta(days=5))
    summary = await waiting.summarise(db_session, rep.user_id, conf, now(), 4)
    assert summary.note.startswith("4 people waiting for room. 1 overdue follow-up no longer holds room. Your inboxes send 5 a day; follow-ups due take 2 of that, so about 3 new people start a day.")
    assert (summary.follow_ups, summary.new_a_day, summary.no_longer_holding) == (2, 3, 1)

    await step(db_session, people["Older"], "waiting", start - timedelta(days=8))
    await _store(db_session, rep, {"outreach": {"inboxes_per_rep": 1, "inbox_cap": 1}})
    conf = await engine.settings(db_session)
    summary = await waiting.summarise(db_session, rep.user_id, conf, now(), 4)
    assert summary.note == "4 people waiting for room. 2 overdue follow-ups no longer hold room. Your inboxes send 1 a day and the follow-ups due take all of it, so new people start again as those clear."

    inbox = await db_session.scalar(select(OutreachInboxRecord).where(OutreachInboxRecord.user_id == rep.user_id))
    inbox.status, inbox.warmup_started_at = "warming", now() - timedelta(days=5)
    await db_session.flush()
    summary = await waiting.summarise(db_session, rep.user_id, conf, now(), 1)
    assert summary.note.startswith("1 person waiting for room. 2 overdue follow-ups no longer hold room. None of your inboxes can send today (") and summary.no_longer_holding == 2


async def test_one_reminder_for_each_rep_follows_the_count_and_closes_by_itself_at_none(db_session):
    rep, people, _conf, start = await scene(db_session, ("One", "Two", "Three"))
    other, theirs, _conf, _start = await scene(db_session, ("Solo",))
    for contact in (*people.values(), *theirs.values()):
        await step(db_session, contact, "waiting", start - timedelta(days=6))

    assert await overdue_reminder.sweep(db_session, now()) == 2
    assert await open_titles(db_session, rep) == ["3 follow-ups are overdue and waiting for your approval"]
    assert await open_titles(db_session, other) == ["1 follow-up is overdue and waiting for your approval"]
    assert [(row.workspace, row.assigned_to_id) for row in await reminders(db_session, rep)] == [("sales", rep.user_id)]
    assert await overdue_reminder.sweep(db_session, now()) == 0  # nothing changed, so nothing is written

    await step(db_session, people["One"], "scheduled", start - timedelta(days=6))  # approved
    assert await overdue_reminder.sweep(db_session, now()) == 1
    assert await open_titles(db_session, rep) == ["2 follow-ups are overdue and waiting for your approval"] and len(await reminders(db_session, rep)) == 1

    await step(db_session, people["Two"], "done", start - timedelta(days=6))  # sent
    await db_session.execute(text("UPDATE enrollments SET status = 'stopped' WHERE contact_id = :c"), {"c": people["Three"]})  # taken out
    assert await overdue_reminder.sweep(db_session, now()) == 1
    assert [(row.status, row.title) for row in await reminders(db_session, rep)] == [("completed", "2 follow-ups are overdue and waiting for your approval")]
    assert await open_titles(db_session, other) == ["1 follow-up is overdue and waiting for your approval"]

    # It closed by itself, not by the rep's hand, so a new one that day is said again.
    await db_session.execute(text("UPDATE enrollments SET status = 'active' WHERE contact_id = :c"), {"c": people["Three"]})
    assert await overdue_reminder.sweep(db_session, now()) == 1
    assert await open_titles(db_session, rep) == ["1 follow-up is overdue and waiting for your approval"]
    # The drafts themselves were never touched.
    assert (await db_session.execute(text("SELECT status FROM sequence_step_runs WHERE enrollment_id IN (SELECT id FROM enrollments WHERE contact_id = :c)"), {"c": people["Three"]})).scalar_one() == "waiting"


async def test_the_reminder_counts_what_the_overdue_section_lists_not_a_draft_that_cant_go(db_session):
    rep, people, conf, start = await scene(db_session, ("Stays", "Rejected"))
    for contact in people.values():
        await step(db_session, contact, "waiting", start - timedelta(days=6))
    # A rejected person's draft sits under Needs you on Review & send, not in Overdue: the task never says more than the rep finds there.
    await db_session.execute(text("UPDATE contacts SET prospect_status = 'rejected' WHERE id = :contact"), {"contact": people["Rejected"]})

    await overdue_reminder.sweep(db_session, now())
    assert await open_titles(db_session, rep) == ["1 follow-up is overdue and waiting for your approval"]
    # The room rule itself is unchanged: neither holds room, and the waiting line counts both.
    assert (await capacity.day_numbers(db_session, rep.user_id, conf, now()))[4] == 2


async def test_a_reminder_the_rep_closed_is_not_raised_again_that_day_and_comes_back_a_later_day_if_some_remain(db_session):
    rep, people, _conf, start = await scene(db_session, ("One", "Two"))
    for contact in people.values():
        await step(db_session, contact, "waiting", start - timedelta(days=6))
    assert await overdue_reminder.sweep(db_session, now()) == 1

    for answer in ("dismissed", "completed"):
        await db_session.execute(text("UPDATE tasks SET status = :answer, completed_at = :at WHERE status = 'open' AND system_key LIKE 'overdue_followups:%'"), {"answer": answer, "at": now()})
        assert await overdue_reminder.sweep(db_session, now()) == 0 and await open_titles(db_session, rep) == []  # their answer stands for the day

        tomorrow = now() + timedelta(days=1)
        assert await overdue_reminder.sweep(db_session, tomorrow) == 1  # still overdue on a later day
        assert await open_titles(db_session, rep) == ["2 follow-ups are overdue and waiting for your approval"]

    for contact in people.values():
        await step(db_session, contact, "scheduled", start - timedelta(days=6))
    assert await overdue_reminder.sweep(db_session, now()) == 1 and await open_titles(db_session, rep) == []
    assert await overdue_reminder.sweep(db_session, now() + timedelta(days=1)) == 0  # none remain: nothing comes back


async def test_each_workspace_gets_its_own_reminder_and_it_lists_with_system_tasks_switched_off(api, db_session):
    assert not get_settings().enable_system_tasks  # production's setting: this one is "for a person", so it lists anyway
    rep, people, _conf, start = await scene(db_session, ("Sales", "Partner"))
    for contact in people.values():
        await step(db_session, contact, "waiting", start - timedelta(days=6))
    await db_session.execute(text("UPDATE enrollments SET workspace = 'partner' WHERE contact_id = :c"), {"c": people["Partner"]})
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": rep.user_id})

    assert await overdue_reminder.sweep(db_session, now()) == 2
    assert sorted((row.workspace, row.title) for row in await reminders(db_session, rep)) == [("partner", "1 follow-up is overdue and waiting for your approval"), ("sales", "1 follow-up is overdue and waiting for your approval")]

    headers = bearer(token_for(rep.user_id, "ae"))
    for extra in ({}, {workspace.HEADER: "partner"}):
        listed = (await api.get("/api/v2/tasks/queue?tz=UTC", headers={**headers, **extra})).json()["items"]
        assert [(item["title"], item["kind"], item["recommended_action"], item["record"]) for item in listed] == [("1 follow-up is overdue and waiting for your approval", "task", "overdue_followups", None)]
        day = (await api.get("/api/v2/my-day", headers={**headers, **extra})).json()
        assert [item["recommended_action"] for item in day["tasks"]] == ["overdue_followups"]


async def test_the_minute_keeps_the_reminders_and_an_error_in_them_never_stops_it(db_session, monkeypatch):
    rep, people, _conf, start = await scene(db_session, ("One",))
    await step(db_session, people["One"], "waiting", start - timedelta(days=6))
    result = await tick.run(db_session, now(), allowed=False)
    assert result["overdue_reminders_changed"] == 1 and await open_titles(db_session, rep) == ["1 follow-up is overdue and waiting for your approval"]

    async def boom(*_args):
        raise RuntimeError("reminder broke")

    monkeypatch.setattr(overdue_reminder, "_sweep", boom)
    result = await tick.run(db_session, now(), allowed=False)
    assert result["overdue_reminders_changed"] == 0 and "campaigns_released" in result
