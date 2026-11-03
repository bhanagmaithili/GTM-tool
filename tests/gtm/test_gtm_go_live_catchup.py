"""The go-live catch-up (spec 40.8): nothing changes until it's told to, what an old Watchtower got wrong goes again, what a rep decided stays decided, and running it twice changes nothing more."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.linkedin_send import queue
from gtm.modules.linkedin_send import settings as send_settings
from gtm.modules.linkedin_send.models import LinkedInSendItemRecord
from gtm.modules.linkedin_send.vocabulary import RETRIED_NOTE
from gtm.modules.outreach import actions, catchup, delivery, linkedin_backlog
from gtm.modules.outreach.models import OutreachDraftRecord, SendAttemptRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, _item
from tests.gtm.test_gtm_outreach import company_for, connect_step, email_step, enrolled, person, rep_actor, sequence_with

OLD, FIXED = "watchtower/0.3.0", "watchtower/0.3.3"
SINCE = WORKING - timedelta(hours=1)
LATER = WORKING + timedelta(hours=1)


@pytest.fixture(autouse=True)
def reachable(monkeypatch):
    monkeypatch.setattr(queue, "may_reach", lambda address: True)


async def _acked(session, rep, name: str, status: str, detail: str | None, client: str = OLD):
    draft = await _approved(session, rep, name)
    await queue.next_items(session, rep.user_id, 10, WORKING)
    item = await _item(session, draft.id)
    await queue.acknowledge(session, rep.user_id, item.id, status, detail, None, None, WORKING, client=client)
    await session.refresh(draft)
    await session.refresh(item)
    return draft, item


async def _like_before_this_release(session, draft, item, *, status: str, detail: str, draft_status: str, run_status: str | None = None) -> None:
    """As production has them: no record of the attempt, and the CRM closed the step."""
    await session.execute(text("DELETE FROM send_attempt WHERE queue_item_id = :id"), {"id": item.id})
    item.status, item.detail, item.attempts, item.not_before, item.picked_at = status, detail, 1, None, WORKING
    draft.status, draft.send_note, draft.delivery_state, draft.reason_code, draft.reason_text, draft.next_attempt_at = draft_status, None, None, None, None, None
    if run_status and draft.run_id:
        run = await session.get(RunRecord, draft.run_id)
        run.status, run.outcome, run.done_at = run_status, status, WORKING
    await session.flush()


async def _run(session, *, apply: bool):
    return await catchup.run(session, apply=apply, now=LATER, since=SINCE)


async def test_a_dry_run_changes_nothing(db_session):
    rep = await rep_actor(db_session)
    draft, item = await _acked(db_session, rep, "Michael", "failed", "Send button not found in the invite dialog")
    await _like_before_this_release(db_session, draft, item, status="not_connected", detail="no Connect button (Follow-only or connections hidden)", draft_status="skipped", run_status="skipped")
    report = await _run(db_session, apply=False)
    assert [(one.before, one.after, one.why) for one in report.changes] == [("skipped", "queued", RETRIED_NOTE)]
    await db_session.flush()
    await db_session.refresh(draft)
    await db_session.refresh(item)
    assert (draft.status, item.status, draft.delivery_state) == ("skipped", "not_connected", None)
    assert await db_session.scalar(select(SendAttemptRecord).where(SendAttemptRecord.queue_item_id == item.id)) is None


async def test_michael_goes_again_and_the_campaign_doesnt_move_twice(db_session):
    """Connection request acked not_connected by 0.3.0. The CRM closed the step and moved on to the email."""
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Michael")
    sequence = await sequence_with(db_session, rep, [connect_step(), email_step(1)])
    enrollment = await enrolled(db_session, rep, sequence, contact)
    draft = await db_session.scalar(select(OutreachDraftRecord).where(OutreachDraftRecord.contact_id == contact))
    draft.body, draft.generated_body, draft.opened_at = "Hi Michael", "Hi Michael", WORKING
    await db_session.flush()
    await actions.approve(db_session, rep, draft.id, WORKING)
    await queue.next_items(db_session, rep.user_id, 10, WORKING)
    item = await _item(db_session, draft.id)
    # As go-live day left it: the CRM closed the step and the campaign moved on.
    await queue.acknowledge(db_session, rep.user_id, item.id, "not_connected", "no Connect button (Follow-only or connections hidden)", None, None, WORKING, client=FIXED)
    await _like_before_this_release(db_session, draft, item, status="not_connected", detail="no Connect button (Follow-only or connections hidden)", draft_status="skipped")
    await engine.advance(db_session, await db_session.get(RunRecord, draft.run_id), status="skipped", outcome="not_connected", at=WORKING)
    await db_session.flush()
    await db_session.refresh(enrollment)
    assert enrollment.current_step == 2
    runs_before = len((await db_session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id))).all())

    report = await _run(db_session, apply=True)
    assert [one.after for one in report.changes] == ["queued"]
    await db_session.refresh(draft)
    await db_session.refresh(item)
    run = await db_session.get(RunRecord, draft.run_id)
    await db_session.refresh(run)
    assert (draft.status, draft.send_note, draft.delivery_state, draft.reason_code) == ("approved", RETRIED_NOTE, "queued", "watchtower_fix")
    assert (item.status, item.attempts, item.not_before, item.picked_at) == ("approved", 0, None, None)
    assert (run.status, run.outcome, run.done_at) == ("waiting", None, None)
    kept = await db_session.scalar(select(SendAttemptRecord).where(SendAttemptRecord.queue_item_id == item.id))
    assert (kept.result, kept.reason_text) == ("not_connected", "no Connect button (Follow-only or connections hidden)")

    # On 0.3.3 it goes, once, with the words that were approved, and the campaign isn't moved on again.
    assert await queue.next_items(db_session, rep.user_id, 10, LATER, client=OLD) == []
    [handed] = await queue.next_items(db_session, rep.user_id, 10, LATER, client=FIXED)
    assert handed["text"] == "Hi Michael"
    await queue.acknowledge(db_session, rep.user_id, item.id, "sent", None, LATER, None, LATER, client=FIXED)
    await db_session.refresh(draft)
    assert draft.status == "sent"
    await db_session.refresh(enrollment)
    assert enrollment.current_step == 2 and enrollment.status == "active"
    assert len((await db_session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id))).all()) == runs_before


async def test_mina_stops_waiting_for_tomorrow(db_session):
    """Failed on 0.3.0, so already due another go the next working morning, which it would also have failed."""
    rep = await rep_actor(db_session)
    draft, item = await _acked(db_session, rep, "Mina", "failed", "Send button not found in the invite dialog")
    assert (item.status, draft.status) == ("approved", "approved") and item.not_before is not None
    assert delivery.of_draft(draft, item) == delivery.RETRYING
    report = await _run(db_session, apply=True)
    assert [(one.before, one.after) for one in report.changes] == [("retrying", "queued")]
    await db_session.refresh(item)
    assert (item.not_before, item.attempts) == (None, 0)


async def test_what_it_replaced_is_kept_as_a_try(db_session):
    rep = await rep_actor(db_session)
    draft, item = await _acked(db_session, rep, "Mina", "failed", "Send button not found in the invite dialog")
    await _like_before_this_release(db_session, draft, item, status="approved", detail="Send button not found in the invite dialog", draft_status="approved")
    await _run(db_session, apply=True)
    kept = await db_session.scalar(select(SendAttemptRecord).where(SendAttemptRecord.queue_item_id == item.id))
    assert (kept.result, kept.reason_text, kept.step_id, kept.client) == ("failed", "Send button not found in the invite dialog", draft.id, None)


async def test_running_it_again_changes_nothing_more(db_session):
    rep = await rep_actor(db_session)
    await _acked(db_session, rep, "Mina", "failed", "Send button not found in the invite dialog")
    paula, paula_item = await _acked(db_session, rep, "Paula", "profile_not_found", None)
    await _like_before_this_release(db_session, paula, paula_item, status="profile_not_found", detail=None, draft_status="skipped", run_status="skipped")
    assert len((await _run(db_session, apply=True)).changes) == 2
    again = await _run(db_session, apply=True)
    assert again.changes == []
    assert again.before == again.after


async def test_a_fixed_watchtowers_no_connect_is_for_the_rep_not_another_go(db_session):
    rep = await rep_actor(db_session)
    draft, item = await _acked(db_session, rep, "Follow", "not_connected", "no Connect button (Follow-only or connections hidden)", client=FIXED)
    kept = await db_session.scalar(select(SendAttemptRecord).where(SendAttemptRecord.queue_item_id == item.id))
    assert kept.client == FIXED
    # Closed by the CRM before this release, by a version whose word counts: it's opened for the rep's answer, and doesn't go again by itself.
    item.status, item.detail, item.attempts, item.picked_at = "not_connected", "no Connect button (Follow-only or connections hidden)", 1, WORKING
    draft.status, draft.delivery_state, draft.reason_code, draft.reason_text = "skipped", None, None, None
    run = await db_session.get(RunRecord, draft.run_id)
    run.status, run.outcome = "skipped", "not_connected"
    await db_session.flush()
    report = await _run(db_session, apply=True)
    assert [one.after for one in report.changes] == ["needs_you"]
    await db_session.refresh(draft)
    await db_session.refresh(item)
    await db_session.refresh(run)
    assert (draft.status, draft.delivery_state, draft.reason_code, item.status, run.status) == ("approved", "needs_you", "no_connect", "not_connected", "waiting")
    assert "no Connect" in draft.reason_text
    assert await queue.next_items(db_session, rep.user_id, 10, LATER, client=FIXED) == []


@pytest.mark.parametrize(("status", "detail", "code", "words"), [("profile_not_found", None, "profile_not_found", "LinkedIn profile not found"), ("blocked", "email required", "email_required", "wants their email"), ("blocked", "note limit", "note_limit", "No more invitation notes"), ("blocked", "note too long", "note_too_long", "over 300 characters")])
async def test_what_only_the_rep_can_fix_is_handed_to_them_with_the_reason(db_session, status, detail, code, words):
    rep = await rep_actor(db_session)
    draft, item = await _acked(db_session, rep, "Paula", status, detail)
    await _like_before_this_release(db_session, draft, item, status=status, detail=detail or "", draft_status="draft" if status == "blocked" else "skipped")
    await _run(db_session, apply=True)
    await db_session.refresh(draft)
    assert draft.status == "approved"
    assert (draft.delivery_state, draft.reason_code) == ("needs_you", code) and words in draft.reason_text


async def test_what_a_rep_decided_stays_decided(db_session):
    rep = await rep_actor(db_session)
    skipped, skipped_item = await _acked(db_session, rep, "Skip", "failed", "Page didn't load")
    await _like_before_this_release(db_session, skipped, skipped_item, status="failed", detail="Page didn't load", draft_status="skipped")
    rewritten, rewritten_item = await _acked(db_session, rep, "Rewrite", "failed", "Page didn't load")
    await _like_before_this_release(db_session, rewritten, rewritten_item, status="failed", detail="Page didn't load", draft_status="draft")
    rewritten.body = "Different words"
    gone, gone_item = await _acked(db_session, rep, "Gone", "failed", "Page didn't load")
    await _like_before_this_release(db_session, gone, gone_item, status="failed", detail="Page didn't load", draft_status="discarded")
    await db_session.flush()
    report = await _run(db_session, apply=True)
    assert report.changes == []
    assert len(report.left) == 3
    for draft, status in ((skipped, "skipped"), (rewritten, "draft"), (gone, "discarded")):
        await db_session.refresh(draft)
        assert draft.status == status


async def test_their_campaign_being_over_stops_it(db_session):
    rep = await rep_actor(db_session)
    draft, item = await _acked(db_session, rep, "Over", "failed", "Page didn't load")
    enrollment = await db_session.get(EnrollmentRecord, draft.enrollment_id)
    enrollment.status = "stopped"
    await db_session.flush()
    report = await _run(db_session, apply=True)
    assert report.changes == [] and "campaign is over" in report.left[0].why
    await db_session.refresh(item)
    assert item.not_before is not None


async def test_a_step_with_a_newer_try_only_counts_that_try(db_session):
    rep = await rep_actor(db_session)
    draft, item = await _acked(db_session, rep, "Twice", "failed", "Page didn't load")
    await _like_before_this_release(db_session, draft, item, status="failed", detail="Page didn't load", draft_status="approved")
    session_item = LinkedInSendItemRecord(id=uuid.uuid4(), rep_user_id=rep.user_id, contact_id=draft.contact_id, draft_id=draft.id, kind="connect", text=item.text, status="approved", approved_at=WORKING + timedelta(minutes=5), attempts=0, created_at=WORKING, updated_at=WORKING)
    db_session.add(session_item)
    await db_session.flush()
    assert (await _run(db_session, apply=True)).changes == []
    await db_session.refresh(item)
    assert item.status == "failed"


# Manual tasks


async def _manual_task(session, rep, name: str):
    """A LinkedIn step for a rep Watchtower doesn't send for: a task beside the campaign, and its note."""
    await session.execute(text("UPDATE linkedin_send_rep SET enabled = false WHERE user_id = :id"), {"id": rep.user_id})
    company = await company_for(session, rep, name=f"{name}Co")
    contact = await person(session, rep, company, name)
    sequence = await sequence_with(session, rep, [connect_step(), email_step(1)], name=f"C{uuid.uuid4().hex[:6]}")
    enrollment = await enrolled(session, rep, sequence, contact)
    run = await session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.kind == "linkedin"))
    return contact, enrollment, run, run.task_id


async def _state_of_task(session, task_id):
    return (await session.execute(text("SELECT status, delivery_state, reason_code, reason_text FROM tasks WHERE id = :id"), {"id": task_id})).one()


async def _close_task(session, task_id, status: str) -> None:
    await session.execute(text("UPDATE tasks SET status = :status, updated_at = :at WHERE id = :id"), {"status": status, "at": WORKING, "id": task_id})


async def _log_by_hand(session, contact, rep) -> None:
    await session.execute(text("INSERT INTO activities (id, type, medium, source, content, created_at, created_by_id, contact_id) VALUES (:id, 'linkedin', 'linkedin', 'manual', 'Connection request', :at, :by, :contact)"), {"id": uuid.uuid4(), "at": WORKING, "by": rep.user_id, "contact": contact})


async def test_a_logged_task_is_done_by_hand_and_never_goes_again(db_session):
    rep = await rep_actor(db_session)
    contact, _, run, task_id = await _manual_task(db_session, rep, "Logged")
    await _log_by_hand(db_session, contact, rep)
    await _close_task(db_session, task_id, "completed")
    note = await db_session.scalar(select(OutreachDraftRecord).where(OutreachDraftRecord.run_id == run.id))
    assert note.status == "draft"
    report = await _run(db_session, apply=True)
    assert [one.after for one in report.changes if one.channel == "linkedin_task"] == ["done_by_hand"]
    assert (await _state_of_task(db_session, task_id))[:2] == ("completed", "done_by_hand")
    await db_session.refresh(note)
    assert note.status == "sent"


@pytest.mark.parametrize("status", ["completed", "dismissed"])
async def test_a_task_closed_without_a_log_asks_the_rep_and_stays_closed(db_session, status):
    rep = await rep_actor(db_session)
    _, _, run, task_id = await _manual_task(db_session, rep, "Closed")
    await db_session.execute(text("DELETE FROM outreach_draft WHERE run_id = :id"), {"id": run.id})
    await _close_task(db_session, task_id, status)
    report = await _run(db_session, apply=True)
    assert [one.after for one in report.changes] == ["needs_you"]
    saved = await _state_of_task(db_session, task_id)
    assert saved[:3] == (status, "needs_you", "closed_without_log") and "closed without a log" in saved[3]
    assert (await _run(db_session, apply=True)).changes == []


async def test_our_own_move_to_review_and_send_isnt_a_rep_closing_a_task(db_session):
    """Production's 29: the backlog tool closed the task when it moved the step to Review & send."""
    rep = await rep_actor(db_session)
    _, _, run, task_id = await _manual_task(db_session, rep, "Moved")
    (await send_settings.rep_of(db_session, rep.user_id)).enabled = True
    await db_session.flush()
    await linkedin_backlog.convert(db_session, apply=True, now=WORKING)
    await db_session.execute(text("UPDATE tasks SET updated_at = :at WHERE id = :id"), {"at": WORKING, "id": task_id})
    assert (await _state_of_task(db_session, task_id))[0] == "dismissed"
    report = await _run(db_session, apply=True)
    assert [one for one in report.changes if one.channel == "linkedin_task"] == []
    assert (await _state_of_task(db_session, task_id))[1] is None


# Emails


async def _email(session, rep, name: str, status: str, **fields):
    company = await company_for(session, rep, name=f"{name}Co")
    contact = await person(session, rep, company, name)
    await enrolled(session, rep, await sequence_with(session, rep, [email_step()], name=f"C{uuid.uuid4().hex[:6]}"), contact)
    draft = await db_draft(session, contact)
    draft.status, draft.body, draft.subject, draft.approved_at, draft.updated_at = status, "Hello", "Hi", WORKING, WORKING
    for key, value in fields.items():
        setattr(draft, key, value)
    await session.flush()
    return draft


async def db_draft(session, contact):
    return await session.scalar(select(OutreachDraftRecord).where(OutreachDraftRecord.contact_id == contact))


async def test_a_failed_email_goes_again_unless_it_may_have_gone(db_session):
    rep = await rep_actor(db_session)
    failed = await _email(db_session, rep, "Failed", "failed", error="Gmail said no.", send_attempts=3)
    unsure = await _email(db_session, rep, "Unsure", "failed", error="This may or may not have gone. Check the Sent folder of a@b.c before trying again.")
    report = await _run(db_session, apply=True)
    assert [(one.person.split()[0], one.after) for one in report.changes] == [("Failed", "retrying")]
    assert "may or may not" in report.left[0].why
    await db_session.refresh(failed)
    await db_session.refresh(unsure)
    assert (failed.status, failed.error, failed.send_attempts, failed.delivery_state) == ("approved", None, 0, "retrying")
    assert (unsure.status, unsure.delivery_state) == ("failed", None)


async def test_the_report_counts_each_rep_before_and_after(db_session):
    rep = await rep_actor(db_session)
    await _email(db_session, rep, "Sent", "sent", sent_at=WORKING)
    await _email(db_session, rep, "Queued", "scheduled", scheduled_for=LATER)
    await _email(db_session, rep, "Bounced", "sent", sent_at=WORKING, bounced_at=WORKING)
    await _email(db_session, rep, "Skipped", "skipped")
    await _acked(db_session, rep, "Mina", "failed", "Send button not found in the invite dialog")
    report = await _run(db_session, apply=False)
    who = "Ada Rep"
    assert {state: report.before[(who, state)] for state in ("sent", "queued", "bounced", "skipped", "retrying")} == {"sent": 1, "queued": 1, "bounced": 1, "skipped": 1, "retrying": 1}
    assert {state: report.after[(who, state)] for state in ("sent", "queued", "bounced", "skipped", "retrying")} == {"sent": 1, "queued": 2, "bounced": 1, "skipped": 1, "retrying": 0}


def test_go_live_is_6am_pacific():
    assert catchup.GO_LIVE == datetime(2026, 11, 2, 14, 0)
