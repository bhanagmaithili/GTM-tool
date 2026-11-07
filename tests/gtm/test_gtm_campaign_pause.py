"""A rep pausing a campaign by hand (spec section 30)."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import select, text

from gtm.modules.context import service as context_service
from gtm.modules.intent import payload as intent_payload
from gtm.modules.intent.models import IntentWatchRecord
from gtm.modules.outreach import actions, drafter, page, pause_notes, pauses, sender
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.pause_models import CampaignPauseRecord
from gtm.modules.outreach.schemas import PauseBody, ResumeBody
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import actions as sequence_actions
from gtm.modules.sequences.models import RunRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from tests.gtm.factories import make_deal
from tests.gtm.test_gtm_outreach import call_step, company_for, draft_of, email_step, enrolled, now, person, rep_actor, sequence_with, written
from tests.gtm.sourcing_helpers import wire_agents
from tests.gtm.test_gtm_outreach_sending import FakeGmail, sessions_of

_d = OutreachDraftRecord
WHY = "They replied on email 2 and want to talk next week."


def body(reason: str = "replied_handling_personally", comment: str = WHY, **fields) -> PauseBody:
    return PauseBody(reason=reason, comment=comment, **fields)


async def scene(session, *steps):
    rep = await rep_actor(session)
    company = await company_for(session, rep)
    contact = await person(session, rep, company, "Dana", phone="+15550100")
    sequence = await sequence_with(session, rep, list(steps) or [email_step(), email_step(2)])
    enrollment = await enrolled(session, rep, sequence, contact)
    return rep, company, contact, enrollment


def test_it_needs_a_known_reason_and_a_real_comment():
    with pytest.raises(ValidationError):
        PauseBody(reason="because", comment=WHY)
    with pytest.raises(ValidationError):
        PauseBody(reason="other", comment="Too short")
    with pytest.raises(ValidationError):
        PauseBody(reason="other", comment="               ")
    assert PauseBody(reason="other", comment="  Exactly fifteen.  ").comment
    with pytest.raises(ValidationError):
        ResumeBody(comment="  ")


async def test_a_pause_holds_everything_and_nothing_can_go(db_session):
    rep, company, contact, enrollment = await scene(db_session)
    draft = await written(db_session, contact)
    view = await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    assert view.reason_label == "Replied, handling it personally" and view.comment == WHY and view.contact_name == "Dana Lee"
    await db_session.refresh(enrollment)
    await db_session.refresh(draft)
    assert enrollment.status == "paused" and (draft.status, draft.hold_reason) == ("held", "manual_pause")
    with pytest.raises(Unprocessable):
        await actions.approve(db_session, rep, draft.id, now())
    with pytest.raises(Unprocessable):
        await actions.send_manually(db_session, rep, draft.id, now())
    with pytest.raises(Unprocessable):
        await actions.mark_sent(db_session, rep, draft.id, now())


async def test_an_approved_and_a_scheduled_email_are_cancelled_and_nothing_sends(db_session, monkeypatch):
    from gtm.platform.config import get_settings

    monkeypatch.setattr(get_settings(), "outreach_nonprod_recipients", "@acme.example")
    rep, _, contact, enrollment = await scene(db_session)
    draft = await written(db_session, contact)
    draft.opened_at, draft.status, draft.approved_by, draft.approved_at, draft.scheduled_for = now(), "scheduled", rep.user_id, now(), now()
    await db_session.commit()
    await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    await db_session.refresh(draft)
    assert (draft.status, draft.scheduled_for) == ("held", None)
    gmail = FakeGmail()
    await sender.run_sends(sessions_of(db_session), gmail, now() + timedelta(hours=1))
    assert gmail.sent == []


async def test_a_send_already_being_made_isnt_pretended_away(db_session):
    rep, _, contact, enrollment = await scene(db_session)
    draft = await written(db_session, contact)
    draft.status, draft.claimed_at = "scheduled", now()
    await db_session.commit()
    await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    await db_session.refresh(draft)
    assert draft.status == "scheduled"


async def test_call_and_linkedin_tasks_leave_my_day(db_session):
    rep, _, _, enrollment = await scene(db_session, call_step())
    run = await db_session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id))
    task = run.task_id
    await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    assert task is not None and await db_session.scalar(text("SELECT status FROM tasks WHERE id = :id"), {"id": task}) == "dismissed"


async def test_only_a_running_reviewed_campaign_and_only_their_own(db_session):
    rep, _, _, enrollment = await scene(db_session)
    await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    with pytest.raises(Unprocessable, match="running"):
        await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    _, _, _, others = await scene(db_session)
    with pytest.raises(Forbidden):
        await pauses.pause_one(db_session, rep, others.id, body(), now())


async def test_old_one_click_pause_and_resume_are_refused_for_a_reviewed_campaign(db_session):
    rep, _, _, enrollment = await scene(db_session)
    with pytest.raises(Unprocessable, match="reason"):
        await sequence_actions.pause(db_session, rep, enrollment.id)
    await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    with pytest.raises(Unprocessable, match="comment"):
        await sequence_actions.resume(db_session, rep, enrollment.id)


async def test_do_not_contact_marks_them_and_resuming_ends_the_campaign(db_session):
    rep, _, contact, enrollment = await scene(db_session)
    view = await pauses.pause_one(db_session, rep, enrollment.id, body("do_not_contact", "They asked us never to write again."), now())
    person_now = await db_session.get(ProspectRecord, contact, populate_existing=True)
    assert person_now.do_not_contact is True and person_now.do_not_contact_reason == "They asked us never to write again." and person_now.do_not_contact_at
    await pauses.resume(db_session, rep, view.id, ResumeBody(comment="Tried it anyway"), now())
    await db_session.refresh(enrollment)
    assert enrollment.status == "stopped"


async def test_someone_leaving_the_company_looks_for_a_replacement(db_session, monkeypatch):
    from gtm.modules.prospect_runs import queueing

    monkeypatch.setattr(queueing, "automatic_allowed", lambda: True)
    await db_session.execute(text("UPDATE studio_job_slots SET studio_id = 'agent-fix', enabled = true WHERE key = 'prospecting.fix'"))
    rep, company, contact, enrollment = await scene(db_session)
    await pauses.pause_one(db_session, rep, enrollment.id, body("contact_left_company", "Their email says they left in August."), now())
    await db_session.flush()
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == "prospecting.fix"))
    assert run.request["mode"] == "replace" and run.request["contact_id"] == str(contact) and run.request["company_id"] == str(company)


async def test_pause_all_takes_every_running_campaign_on_the_account(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    sequence = await sequence_with(db_session, rep, [email_step(), email_step(2)])
    people = [await person(db_session, rep, company, name) for name in ("One", "Two")]
    enrollments = [await enrolled(db_session, rep, sequence, contact) for contact in people]
    result = await pauses.pause_account(db_session, rep, company, body("account_on_hold", "Acquisition, so everything waits till Q2."), now())
    assert (result.paused, result.skipped) == (2, 0)
    for enrollment in enrollments:
        await db_session.refresh(enrollment)
        assert enrollment.status == "paused"
    assert len((await db_session.scalars(select(CampaignPauseRecord))).all()) == 2


async def test_resuming_writes_held_drafts_again_and_they_need_approving_again(db_session):
    rep, _, contact, enrollment = await scene(db_session)
    draft = await written(db_session, contact, body="Edited by hand")
    draft.edited, draft.status, draft.approved_by, draft.approved_at, draft.opened_at = True, "approved", rep.user_id, now(), now()
    await db_session.commit()
    view = await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    resumed = await pauses.resume(db_session, rep, view.id, ResumeBody(comment="We spoke, carry on"), now() + timedelta(days=1))
    assert resumed.resumed_at and resumed.resume_comment == "We spoke, carry on"
    await db_session.refresh(enrollment)
    await db_session.refresh(draft)
    assert enrollment.status == "active"
    assert (draft.status, draft.hold_reason, draft.body, draft.subject, draft.edited, draft.approved_at, draft.opened_at, draft.drafting_run_id) == ("draft", None, None, None, False, None, None, None)
    await wire_agents(db_session, "outreach_drafter")
    # A week on: the resumed step is due at the campaign's next sending hours, which from a Friday evening or a weekend is Monday morning, so two days could fall short.
    assert await drafter.plan(db_session, now() + timedelta(days=7), allowed=True) == 1
    with pytest.raises(NotFound):
        await pauses.resume(db_session, rep, view.id, ResumeBody(comment="Again"), now())


async def test_a_steps_own_fixed_words_are_kept(db_session):
    rep, _, contact, enrollment = await scene(db_session, email_step(ai_draft=False, subject="Hello", body="Fixed words"))
    draft = await draft_of(db_session, contact)
    # The step's words stay. It only gets what the one check on everything that goes out adds.
    assert draft.body == "Hi Dana,\n\nFixed words"
    view = await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    await pauses.resume(db_session, rep, view.id, ResumeBody(comment="Carry on"), now())
    await db_session.refresh(draft)
    assert draft.status == "draft" and draft.body == "Hi Dana,\n\nFixed words"


async def test_a_resume_date_makes_a_task_and_keeping_it_paused_moves_it(db_session):
    rep, _, _, enrollment = await scene(db_session)
    on = (now() + timedelta(days=10)).date()
    view = await pauses.pause_one(db_session, rep, enrollment.id, body("replied_not_now", "Asked me to come back in two weeks.", resume_on=on), now())
    task = (await db_session.execute(text("SELECT title, status, due_at, assigned_to_id FROM tasks WHERE system_key = :key"), {"key": f"campaign_resume:{view.id}"})).one()
    assert task.title == "Resume campaign for Dana Lee?" and task.status == "open" and task.due_at.date() == on and task.assigned_to_id == rep.user_id
    later = on + timedelta(days=7)
    moved = await pauses.keep_paused(db_session, rep, view.id, later, now())
    assert moved.resume_on == later
    assert (await db_session.execute(text("SELECT due_at FROM tasks WHERE system_key = :key AND status = 'open'"), {"key": f"campaign_resume:{view.id}"})).one().due_at.date() == later
    await pauses.resume(db_session, rep, view.id, ResumeBody(comment="Back on"), now())
    assert await db_session.scalar(text("SELECT status FROM tasks WHERE system_key = :key"), {"key": f"campaign_resume:{view.id}"}) == "completed"


async def test_it_shows_on_the_timeline_review_and_send_and_the_context(db_session):
    rep, company, contact, enrollment = await scene(db_session)
    view = await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    content = (await db_session.scalars(text("SELECT content FROM activities WHERE contact_id = :c AND source = 'campaign'"), {"c": contact})).all()
    assert content == [f"Campaign paused by {rep.name}: Replied, handling it personally - {WHY}"]
    review = await page.build(db_session, rep, None, "UTC", now())
    assert [item.id for item in review.paused] == [view.id] and review.due_today == [] and review.upcoming == []
    context = await context_service.for_contact(db_session, contact, now())
    assert context["pauses"][0]["reason"] == "replied_handling_personally" and context["pauses"][0]["comment"] == WHY
    account_context = await context_service.for_account(db_session, company, now())
    assert account_context["pauses"][0]["contact_id"] == str(contact)

    await pauses.resume(db_session, rep, view.id, ResumeBody(comment="We talked, carry on"), now())
    content = (await db_session.scalars(text("SELECT content FROM activities WHERE contact_id = :c AND source = 'campaign' ORDER BY created_at, content"), {"c": contact})).all()
    assert f"Campaign resumed by {rep.name}: We talked, carry on" in content
    assert (await page.build(db_session, rep, None, "UTC", now())).paused == []
    assert (await context_service.for_contact(db_session, contact, now()))["pauses"][0]["resume_comment"] == "We talked, carry on"


async def test_the_intent_agent_gets_it_as_a_rep_note(db_session):
    rep, company, _, enrollment = await scene(db_session)
    deal = await make_deal(db_session, company, name="Acme deal")
    await pauses.pause_one(db_session, rep, enrollment.id, body("replied_not_now", "Asked me to come back in two weeks."), now())
    watch = IntentWatchRecord(id=uuid.uuid4(), domain=f"{uuid.uuid4().hex[:6]}.com", company_name="Acme", company_id=company, deal_id=deal, segment="active", sweep_state={}, created_at=now(), updated_at=now())
    db_session.add(watch)
    await db_session.flush()
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="intent.tracking", status="queued", is_test=False, queued_at=now(), counts={}, skipped=[], request={"mode": "scan", "watch_ids": [str(watch.id)]})
    built = await intent_payload.build(db_session, run, now())
    note = json.loads(built["data"])["items"][0]["rep_notes"][0]
    assert (note["reason"], note["effect"], note["comment"]) == ("replied_not_now", "keep_watching_re_engage", "Asked me to come back in two weeks.")


def test_what_each_reason_means_to_intent():
    assert pause_notes.FOR_INTENT["do_not_contact"] == "stop_tracking_person" and pause_notes.FOR_INTENT["meeting_booked"] == "engaged" and pause_notes.FOR_INTENT["in_active_conversation_elsewhere"] == "engaged"


async def test_a_dedupe_moves_a_pause_with_the_person(db_session):
    from gtm.modules.migration import dedupe

    refs = await dedupe.references(db_session)
    assert ("campaign_pause", "contact_id", ("id",)) in refs and ("contact_linkedin_link", "contact_id", ("id",)) in refs
