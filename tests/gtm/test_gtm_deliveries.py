"""What a rep does with a step that needs them, and the card that shows what went out (spec 40.3 and 40.6)."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from gtm.integrations.gmail import GmailError
from gtm.modules.linkedin_send import queue
from gtm.modules.outreach import deliveries, delivery, step_actions
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import RunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, _item
from tests.gtm.test_gtm_outreach import connect_step, email_step, rep_actor
from tests.gtm.test_gtm_outreach_sending import FakeGmail, approved, fresh, moment, reachable, scene, tick, workspace_in_utc  # noqa: F401

OLD_ACK = "no Connect button (Follow-only or connections hidden)"


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


@pytest.fixture(autouse=True)
def reachable_on_linkedin(monkeypatch):
    monkeypatch.setattr(queue, "may_reach", lambda address: True)


async def _needs_you(session, rep, name="Dana", status="not_connected", detail=OLD_ACK, **kwargs):
    draft = await _approved(session, rep, name, **kwargs)
    item_id = next(row["item_id"] for row in await queue.next_items(session, rep.user_id, 10, WORKING) if row["contact_id"] == draft.contact_id)
    await queue.acknowledge(session, rep.user_id, item_id, status, detail, None, None, WORKING, client="watchtower/0.3.3")
    return await session.get(OutreachDraftRecord, draft.id, populate_existing=True)


# Retry


async def test_retry_puts_it_back_on_the_queue(db_session, gmail):
    rep = await rep_actor(db_session)
    draft = await _needs_you(db_session, rep)
    await step_actions.retry(db_session, rep, draft.id, None, gmail, WORKING)
    await db_session.refresh(draft)
    item = await _item(db_session, draft.id)
    assert (draft.status, draft.delivery_state, draft.reason_text) == ("approved", None, None)
    assert (item.status, item.attempts, item.not_before) == ("approved", 0, None)
    assert delivery.of_draft(draft, item) == delivery.QUEUED
    assert [row["item_id"] for row in await queue.next_items(db_session, rep.user_id, 10, WORKING)] == [item.id]


async def test_retry_with_new_words_sends_those_words(db_session, gmail):
    rep = await rep_actor(db_session)
    draft = await _needs_you(db_session, rep, status="blocked", detail="note too long")
    assert draft.reason_code == "note_too_long"
    with pytest.raises(Unprocessable, match="cuts a connection note"):
        await step_actions.retry(db_session, rep, draft.id, "x" * 301, gmail, WORKING)
    await step_actions.retry(db_session, rep, draft.id, "A shorter note.", gmail, WORKING)
    [handed] = await queue.next_items(db_session, rep.user_id, 10, WORKING)
    assert handed["text"] == "A shorter note."
    await db_session.refresh(draft)
    assert draft.body == "A shorter note." and draft.edited is True


async def test_a_failed_email_goes_again_only_if_it_hasnt_already_gone(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    gmail.fail_send = GmailError("Gmail couldn't send it (400).", status=400, permanent=True)
    await tick(db_session, gmail, moment())
    await fresh(db_session, draft)
    assert draft.delivery_state == "needs_you" and "Gmail didn't accept" in draft.reason_text
    gmail.fail_send = None
    # It turns out it's in the Sent folder.
    address = (await db_session.get(ProspectRecord, contact)).email
    gmail.sent.append({"message": {"To": address, "Subject": draft.subject}, "thread_id": None, "text": ""})
    with pytest.raises(Unprocessable, match="already went"):
        await step_actions.retry(db_session, rep, draft.id, None, gmail, moment())
    await fresh(db_session, draft)
    assert draft.status == "failed"
    gmail.sent.clear()
    await step_actions.retry(db_session, rep, draft.id, None, gmail, moment())
    await fresh(db_session, draft)
    assert (draft.status, draft.delivery_state) == ("approved", None)
    assert (await tick(db_session, gmail, moment()))["sent"] == 1


# Do it by hand


async def test_done_by_hand_logs_it_and_it_never_goes_again(db_session):
    rep = await rep_actor(db_session)
    draft = await _needs_you(db_session, rep, steps=[connect_step(), email_step(1)])
    await step_actions.done_by_hand(db_session, rep, draft.id, "Sent from my phone", WORKING)
    await db_session.refresh(draft)
    assert (draft.status, draft.delivery_state, draft.reason_text) == ("sent", "done_by_hand", "Sent from my phone")
    assert delivery.of_draft(draft) == delivery.DONE_BY_HAND
    logged = (await db_session.execute(text("SELECT count(*) FROM activities WHERE contact_id = :id AND type = 'linkedin'"), {"id": draft.contact_id})).scalar()
    assert logged == 1
    run = await db_session.get(RunRecord, draft.run_id, populate_existing=True)
    assert run.status == "done"
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    with pytest.raises(Unprocessable, match="already gone"):
        await step_actions.done_by_hand(db_session, rep, draft.id, None, WORKING)


async def test_nothing_changes_while_watchtower_has_it(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    await queue.next_items(db_session, rep.user_id, 10, WORKING)
    with pytest.raises(Unprocessable, match="Watchtower has this one"):
        await step_actions.done_by_hand(db_session, rep, draft.id, None, WORKING)


# Skip


async def test_skip_ends_the_step_and_the_campaign_moves_on(db_session):
    rep = await rep_actor(db_session)
    draft = await _needs_you(db_session, rep, steps=[connect_step(), email_step(1)])
    await step_actions.skip(db_session, rep, draft.id, WORKING)
    await db_session.refresh(draft)
    run = await db_session.get(RunRecord, draft.run_id, populate_existing=True)
    assert (draft.status, draft.delivery_state) == ("skipped", None) and run.status == "skipped"
    assert delivery.of_draft(draft) == delivery.SKIPPED
    following = await db_session.scalar(select(RunRecord).where(RunRecord.enrollment_id == run.enrollment_id, RunRecord.step_number == 2))
    assert following is not None


# The card


async def test_the_card_counts_each_state_and_lists_what_needs_them_first(db_session):
    rep = await rep_actor(db_session)
    waiting = await _approved(db_session, rep, "Wes")
    needing = await _needs_you(db_session, rep, "Nia")
    sent = await _approved(db_session, rep, "Sam")
    item = await _item(db_session, sent.id)
    item.status, item.picked_at = "picked", WORKING
    await db_session.flush()
    await queue.acknowledge(db_session, rep.user_id, item.id, "sent", None, WORKING, None, WORKING, client="watchtower/0.3.3")
    board = await deliveries.build(db_session, rep, None, "UTC", None, None, WORKING + timedelta(minutes=5))
    assert (board.counts.sent, board.counts.queued, board.counts.retrying, board.counts.needs_you) == (1, 1, 0, 1)
    assert [row.id for row in board.items] == [needing.id, waiting.id, sent.id]
    top = board.items[0]
    assert top.state == "needs_you" and "no Connect" in top.reason and top.linkedin_url
    assert (await deliveries.build(db_session, rep, None, "UTC", None, "sent", WORKING + timedelta(minutes=5))).counts.sent == 1
    assert [row.id for row in (await deliveries.build(db_session, rep, None, "UTC", None, "sent", WORKING + timedelta(minutes=5))).items] == [sent.id]


async def test_what_needs_them_stays_on_the_card_after_today(db_session):
    rep = await rep_actor(db_session)
    needing = await _needs_you(db_session, rep)
    board = await deliveries.build(db_session, rep, None, "UTC", None, None, WORKING + timedelta(days=9))
    assert [row.id for row in board.items] == [needing.id] and board.items[0].earlier is True


async def test_a_retrying_step_says_when_and_which_try(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    item_id = (await queue.next_items(db_session, rep.user_id, 10, WORKING))[0]["item_id"]
    await queue.acknowledge(db_session, rep.user_id, item_id, "failed", "page", None, None, WORKING, client="watchtower/0.3.3")
    [row] = (await deliveries.build(db_session, rep, None, "UTC", None, None, WORKING)).items
    assert (row.id, row.state, row.attempt, row.attempts_max) == (draft.id, "retrying", 1, 3)
    assert row.next_attempt_at.replace(tzinfo=None) == WORKING + timedelta(minutes=30) and "behave as expected" in row.reason


async def test_a_rep_sees_their_own_and_an_admin_or_the_sales_head_chooses(db_session):
    rep = await rep_actor(db_session)
    other = await rep_actor(db_session)
    with pytest.raises(Forbidden):
        await deliveries.build(db_session, other, rep.user_id, "UTC", None, None, WORKING)
    for role in ("admin", "sales_head"):
        boss = Actor(user_id=await make_user(db_session, role=role, email=f"{role}.{uuid.uuid4().hex[:6]}@beacon.li"), email="b@beacon.li", name="Boss", role=role)
        assert (await deliveries.build(db_session, boss, rep.user_id, "UTC", None, None, WORKING)).rep.id == rep.user_id


async def test_the_email_line_says_how_far_through_the_day_an_inbox_is(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    await approved(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    board = await deliveries.build(db_session, rep, None, "UTC", None, None, moment())
    assert sum(line.sent for line in board.email_lines) == 1 and all(line.cap > 0 for line in board.email_lines) and board.no_inbox is False


# The Outreach tab


async def test_the_outreach_tab_shows_every_try(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    item_id = (await queue.next_items(db_session, rep.user_id, 10, WORKING))[0]["item_id"]
    await queue.acknowledge(db_session, rep.user_id, item_id, "failed", "Send button not found", None, None, WORKING, client="watchtower/0.3.3")
    [step] = (await deliveries.for_contact(db_session, draft.contact_id)).steps
    assert step.state == "retrying" and [(one.attempt_no, one.result, one.reason, one.client) for one in step.attempts] == [(1, "Didn't go", "Send button not found", "watchtower/0.3.3")]


# Manual tasks, which only the go-live catch-up marks


async def _closed_task(session, rep, state="needs_you"):
    from tests.gtm.test_gtm_go_live_catchup import _close_task, _manual_task

    contact, _enrollment, run, task_id = await _manual_task(session, rep, f"T{uuid.uuid4().hex[:4]}")
    await session.execute(text("DELETE FROM outreach_draft WHERE run_id = :id"), {"id": run.id})
    await _close_task(session, task_id, "dismissed")
    await session.execute(text("UPDATE tasks SET delivery_state = :state, reason_text = 'Did you send it?', completed_at = :at WHERE id = :id"), {"state": state, "at": WORKING, "id": task_id})
    return contact, task_id


async def test_a_closed_task_stays_closed_until_the_rep_answers(db_session):
    rep = await rep_actor(db_session)
    contact, task_id = await _closed_task(db_session, rep)
    board = await deliveries.build(db_session, rep, None, "UTC", None, None, WORKING)
    assert [(row.kind, row.id, row.state) for row in board.items if row.kind == "task"] == [("task", task_id, "needs_you")]
    # They sent it: it's logged, and it stays closed.
    await step_actions.task_done_by_hand(db_session, rep, task_id, "Connection request", WORKING)
    row = (await db_session.execute(text("SELECT status, delivery_state FROM tasks WHERE id = :id"), {"id": task_id})).one()
    assert tuple(row) == ("dismissed", "done_by_hand")
    assert (await db_session.execute(text("SELECT count(*) FROM activities WHERE contact_id = :id AND type = 'linkedin'"), {"id": contact})).scalar() == 1


async def test_they_can_reopen_or_set_aside_their_own_closed_task_and_nobody_elses(db_session):
    rep = await rep_actor(db_session)
    other = await rep_actor(db_session)
    _, task_id = await _closed_task(db_session, rep)
    with pytest.raises(Unprocessable, match="your tasks"):
        await step_actions.task_retry(db_session, other, task_id, WORKING)
    await step_actions.task_retry(db_session, rep, task_id, WORKING)
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE id = :id"), {"id": task_id})).scalar() == "open"
    _, second = await _closed_task(db_session, rep)
    await step_actions.task_skip(db_session, rep, second, WORKING)
    board = await deliveries.build(db_session, rep, None, "UTC", None, None, WORKING)
    assert second not in [row.id for row in board.items]
