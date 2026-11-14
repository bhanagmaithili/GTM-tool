"""Every LinkedIn step gets its note written, a rep whose Watchtower never checked in isn't waited on, and a typed message can go through Watchtower."""
from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import func, select, text

from gtm.modules.linkedin_send import queue, settings as send_settings, typed, views
from gtm.modules.linkedin_send.models import LinkedInSendItemRecord
from gtm.modules.outreach import actions, linkedin_backlog
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences import views as sequence_views
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.modules.sequences.vocabulary import MANUAL_TASK
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import bearer, token_for
from tests.gtm.test_gtm_outreach import company_for, connect_step, email_step, enrolled, person, rep_actor, sends_through_watchtower, sequence_with

WORKING = datetime(2026, 11, 3, 18, 0)
_q = LinkedInSendItemRecord


@pytest.fixture(autouse=True)
def reachable(monkeypatch):
    monkeypatch.setattr(queue, "may_reach", lambda address: True)
    monkeypatch.setattr(typed, "may_reach", lambda address: True)


async def _switched_on_without_watchtower(session, rep) -> None:
    await sends_through_watchtower(session, rep.user_id)
    (await send_settings.rep_of(session, rep.user_id)).last_poll_at = None
    await session.flush()


async def _campaign(session, rep):
    company = await company_for(session, rep)
    contact = await person(session, rep, company, "Dana")
    enrollment = await enrolled(session, rep, await sequence_with(session, rep, [connect_step(), email_step()]), contact)
    return contact, enrollment


async def _task_of(session, run: RunRecord):
    return (await session.execute(text("SELECT id, status FROM tasks WHERE id = :id"), {"id": run.task_id})).first()


async def _side_run(session, enrollment) -> RunRecord:
    return await session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.outcome == MANUAL_TASK))


async def _draft(session, run_id) -> OutreachDraftRecord | None:
    return await session.scalar(select(OutreachDraftRecord).where(OutreachDraftRecord.run_id == run_id).execution_options(populate_existing=True))


async def test_a_rep_whose_watchtower_never_checked_in_isnt_waited_on(db_session):
    rep = await rep_actor(db_session)
    await _switched_on_without_watchtower(db_session, rep)
    assert await send_settings.sending_on(db_session, rep.user_id) is False
    mine = await views.for_me(db_session, rep.user_id, WORKING)
    assert (mine.on, mine.connected) == (True, False)

    _, enrollment = await _campaign(db_session, rep)
    side = await _side_run(db_session, enrollment)
    assert side is not None and (await db_session.get(EnrollmentRecord, enrollment.id)).current_step == 2

    (await send_settings.rep_of(db_session, rep.user_id)).last_poll_at = WORKING
    assert await send_settings.sending_on(db_session, rep.user_id) is True
    assert (await views.for_me(db_session, rep.user_id, WORKING)).connected is True


async def test_a_manual_step_gets_its_note_written_and_the_window_can_read_it(db_session):
    rep = await rep_actor(db_session)
    await _switched_on_without_watchtower(db_session, rep)
    contact, enrollment = await _campaign(db_session, rep)
    side = await _side_run(db_session, enrollment)
    draft = await _draft(db_session, side.id)
    assert draft is not None and draft.channel == "linkedin_connect" and draft.status == "draft"

    draft.body = "Hi Dana, let's connect."
    await db_session.flush()
    view = await sequence_views.enrollment_view(db_session, await db_session.get(EnrollmentRecord, enrollment.id))
    assert next(run for run in view.runs if run.task_id == side.task_id).body == "Hi Dana, let's connect."


async def test_doing_the_task_by_hand_closes_its_note_and_leaves_the_campaign_alone(db_session):
    rep = await rep_actor(db_session)
    await _switched_on_without_watchtower(db_session, rep)
    _, enrollment = await _campaign(db_session, rep)
    side = await _side_run(db_session, enrollment)
    assert await engine.complete_task(db_session, side.task_id) is True
    assert (await _draft(db_session, side.id)).status == "sent"
    assert (await db_session.get(EnrollmentRecord, enrollment.id)).current_step == 2


@pytest.mark.usefixtures("verify_off")
async def test_marking_the_note_sent_closes_the_task_and_leaves_the_campaign_alone(db_session):
    rep = await rep_actor(db_session)
    await _switched_on_without_watchtower(db_session, rep)
    _, enrollment = await _campaign(db_session, rep)
    side = await _side_run(db_session, enrollment)
    draft = await _draft(db_session, side.id)
    draft.body = "Hi Dana, let's connect."
    await db_session.flush()
    task_id = side.task_id
    await actions.approve(db_session, rep, draft.id, WORKING)
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE id = :id"), {"id": task_id})).scalar() == "completed"
    assert (await db_session.get(EnrollmentRecord, enrollment.id)).current_step == 2


async def _old_manual_task(session, rep):
    """As tasks were made before notes were written: a side run with a task and no draft."""
    await _switched_on_without_watchtower(session, rep)
    contact, enrollment = await _campaign(session, rep)
    side = await _side_run(session, enrollment)
    await session.execute(text("DELETE FROM outreach_draft WHERE run_id = :id"), {"id": side.id})
    # Production's side runs from then don't hold their task's id.
    task_id, side.task_id = side.task_id, None
    await session.flush()
    side.old_task_id = task_id
    return contact, enrollment, side


async def test_the_backlog_changes_nothing_until_applied_and_can_run_again(db_session):
    rep = await rep_actor(db_session)
    _, _, side = await _old_manual_task(db_session, rep)
    seen = await linkedin_backlog.convert(db_session, apply=False, now=WORKING)
    assert sum(seen.values()) == 1 and list(seen)[0][1] == "note written, task stays"
    assert await _draft(db_session, side.id) is None

    await linkedin_backlog.convert(db_session, apply=True, now=WORKING)
    draft = await _draft(db_session, side.id)
    assert draft is not None and side.task_id == side.old_task_id and (await _task_of(db_session, side)).status == "open"
    # Done by hand now, the task closes its note.
    draft.body = "Hi Dana"
    await engine.complete_task(db_session, side.task_id)
    assert (await _draft(db_session, side.id)).status == "sent"

    assert not await linkedin_backlog.convert(db_session, apply=True, now=WORKING)
    assert await db_session.scalar(select(OutreachDraftRecord.id).where(OutreachDraftRecord.run_id == side.id).limit(2)) == draft.id


async def test_running_the_backlog_twice_writes_one_note(db_session):
    rep = await rep_actor(db_session)
    _, _, side = await _old_manual_task(db_session, rep)
    await linkedin_backlog.convert(db_session, apply=True, now=WORKING)
    again = await linkedin_backlog.convert(db_session, apply=True, now=WORKING)
    assert list(again)[0][1] == "already has its note, task stays"
    assert len((await db_session.scalars(select(OutreachDraftRecord.id).where(OutreachDraftRecord.run_id == side.id))).all()) == 1


async def test_once_watchtower_is_connected_the_backlog_moves_to_review_and_send(db_session):
    rep = await rep_actor(db_session)
    _, enrollment, side = await _old_manual_task(db_session, rep)
    task_id, step_number = side.old_task_id, side.step_number
    (await send_settings.rep_of(db_session, rep.user_id)).last_poll_at = WORKING
    seen = await linkedin_backlog.convert(db_session, apply=True, now=WORKING)
    assert list(seen)[0][1] == "moves to Review & send"
    run = await db_session.get(RunRecord, side.id, populate_existing=True)
    assert (run.status, run.outcome, run.task_id, run.step_number) == ("waiting", None, None, step_number)
    assert (await _draft(db_session, run.id)).status == "draft"
    assert (await db_session.execute(text("SELECT status FROM tasks WHERE id = :id"), {"id": task_id})).scalar() == "dismissed"

    # When it goes, the campaign has already moved on, and stays where it is.
    await engine.advance(db_session, run, status="done", outcome="sent", at=WORKING)
    assert (await db_session.get(EnrollmentRecord, enrollment.id)).current_step == 2


async def _someone(session, rep) -> ProspectRecord:
    contact_id = await person(session, rep, await company_for(session, rep), "Dana")
    return await session.get(ProspectRecord, contact_id)


async def test_a_typed_message_goes_through_watchtower_and_lands_on_the_timeline(db_session):
    rep = await rep_actor(db_session)
    await sends_through_watchtower(db_session, rep.user_id)
    contact = await _someone(db_session, rep)
    item = await typed.send(db_session, rep.user_id, contact.id, "connect", "  Hi Dana  ", WORKING)
    assert (item.draft_id, item.text, item.status) == (None, "Hi Dana", "approved")

    handed = await queue.next_items(db_session, rep.user_id, 5, WORKING)
    assert [(row["item_id"], row["text"], row["campaign_step_id"]) for row in handed] == [(item.id, "Hi Dana", None)]
    await queue.acknowledge(db_session, rep.user_id, item.id, "sent", None, WORKING, None, WORKING)
    logged = (await db_session.execute(text("SELECT content, metadata FROM activities WHERE contact_id = :id AND type = 'linkedin'"), {"id": contact.id})).first()
    assert logged.content == "Hi Dana" and logged.metadata["via"] == "watchtower" and logged.metadata["typed"] is True
    fresh = await db_session.get(ProspectRecord, contact.id, populate_existing=True)
    assert fresh.linkedin_status == "sent"


@pytest.mark.parametrize(("change", "words"), [
    ({"do_not_contact": True}, "do not contact"),
    ({"linkedin_url": None}, "no LinkedIn profile"),
])  # fmt: skip
async def test_a_typed_message_stops_where_a_campaign_step_would(db_session, change, words):
    rep = await rep_actor(db_session)
    await sends_through_watchtower(db_session, rep.user_id)
    contact = await _someone(db_session, rep)
    for key, value in change.items():
        setattr(contact, key, value)
    await db_session.flush()
    with pytest.raises(Unprocessable, match=words):
        await typed.send(db_session, rep.user_id, contact.id, "message", "Hi", WORKING)
    assert await db_session.scalar(select(_q.id).where(_q.contact_id == contact.id)) is None


async def test_a_typed_message_needs_watchtower_words_and_nothing_already_waiting(db_session):
    rep = await rep_actor(db_session)
    contact = await _someone(db_session, rep)
    await _switched_on_without_watchtower(db_session, rep)
    with pytest.raises(Unprocessable, match="isn't connected"):
        await typed.send(db_session, rep.user_id, contact.id, "message", "Hi", WORKING)
    await sends_through_watchtower(db_session, rep.user_id)
    with pytest.raises(Unprocessable, match="Write the message"):
        await typed.send(db_session, rep.user_id, contact.id, "message", "   ", WORKING)
    with pytest.raises(Unprocessable, match="300 characters"):
        await typed.send(db_session, rep.user_id, contact.id, "connect", "x" * 301, WORKING)
    await typed.send(db_session, rep.user_id, contact.id, "message", "Hi", WORKING)
    with pytest.raises(Unprocessable, match="already has a message"):
        await typed.send(db_session, rep.user_id, contact.id, "message", "Hi again", WORKING)


async def test_a_typed_message_someone_opted_out_of_after_sending_is_held_back(db_session):
    rep = await rep_actor(db_session)
    await sends_through_watchtower(db_session, rep.user_id)
    contact = await _someone(db_session, rep)
    await typed.send(db_session, rep.user_id, contact.id, "message", "Hi", WORKING)
    contact.do_not_contact = True
    await db_session.flush()
    assert await queue.next_items(db_session, rep.user_id, 5, WORKING) == []


@pytest.mark.parametrize(("status", "words"), [("not_connected", "aren't connected"), ("profile_not_found", "couldn't find"), ("blocked", "didn't go")])
async def test_a_typed_message_that_doesnt_go_tells_the_rep_in_their_own_words(db_session, status, words):
    rep = await rep_actor(db_session)
    await sends_through_watchtower(db_session, rep.user_id)
    contact = await _someone(db_session, rep)
    item = await typed.send(db_session, rep.user_id, contact.id, "message", "Hi Dana", WORKING)
    await queue.next_items(db_session, rep.user_id, 5, WORKING)
    await queue.acknowledge(db_session, rep.user_id, item.id, status, None, None, None, WORKING)
    task = (await db_session.execute(text("SELECT title, description, assigned_to_id FROM tasks WHERE system_key = :key"), {"key": f"linkedin_typed:{item.id}"})).first()
    assert "didn't go" in task.title and words in task.description and "Hi Dana" in task.description and task.assigned_to_id == rep.user_id


async def test_the_route_sends_as_the_rep_and_refuses_while_viewing_as_them(api, db_session):
    rep = await rep_actor(db_session)
    await sends_through_watchtower(db_session, rep.user_id)
    contact = await _someone(db_session, rep)
    viewing = await api.post(f"/api/v2/linkedin-send/contacts/{contact.id}/send", json={"kind": "message", "text": "Hi"}, headers=bearer(token_for(rep.user_id, "ae", impersonated_by=rep.user_id)))
    assert viewing.status_code == 403
    sent = await api.post(f"/api/v2/linkedin-send/contacts/{contact.id}/send", json={"kind": "message", "text": "Hi"}, headers=bearer(token_for(rep.user_id, "ae")))
    assert sent.status_code == 200 and "Watchtower only reads LinkedIn" in sent.json()["note"]


@pytest.mark.parametrize(("words", "says"), [("x " * 250, "one long block"), ("Hi {{first_name}}, good to meet you.", "placeholder")])
async def test_a_typed_message_that_cant_be_read_comes_back_to_them_and_isnt_queued(db_session, words, says):
    rep = await rep_actor(db_session)
    await sends_through_watchtower(db_session, rep.user_id)
    contact = await _someone(db_session, rep)
    with pytest.raises(Unprocessable, match=says):
        await typed.send(db_session, rep.user_id, contact.id, "message", words, WORKING)
    assert await db_session.scalar(select(func.count()).select_from(LinkedInSendItemRecord).where(LinkedInSendItemRecord.contact_id == contact.id)) == 0

