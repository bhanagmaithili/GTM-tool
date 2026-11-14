"""The acceptance wait for LinkedIn messages: in manual mode too, all waiting messages back on acceptance, and ended after 30 days unanswered."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import select, text

from gtm.modules.linkedin_send import events, not_accepted
from gtm.modules.linkedin_send.models import LinkedInSeenRecord
from gtm.modules.linkedin_send.schemas import SendEvent
from gtm.modules.outreach import linkedin_rules, linkedin_touch, tick
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences import views as sequence_views
from gtm.modules.sequences.models import RunRecord
from tests.gtm.test_gtm_outreach import company_for, email_step, enrolled, message_step, person, rep_actor, sequence_with

WORKING = datetime(2026, 11, 3, 18, 0)
URL = "https://www.linkedin.com/in/dana-wait/"


async def _scene(session, *, sending: bool, link: str | None = "pending", steps=None, name="Dana"):
    rep = await rep_actor(session)
    if not sending:
        await session.execute(text("UPDATE linkedin_send_rep SET enabled = false WHERE user_id = :id"), {"id": rep.user_id})
    company = await company_for(session, rep, name=f"{name}Co{uuid.uuid4().hex[:4]}")
    contact = await person(session, rep, company, name, linkedin_url=URL)
    if link:
        await linkedin_touch.set_link(session, contact, rep.user_id, link, WORKING)
    sequence = await sequence_with(session, rep, steps or [message_step(), message_step(1), email_step(1)], name=f"Wait {uuid.uuid4().hex[:6]}")
    return rep, contact, await enrolled(session, rep, sequence, contact)


async def _runs(session, enrollment):
    return (await session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id).order_by(RunRecord.step_number).execution_options(populate_existing=True))).all()


async def test_in_manual_mode_a_message_to_a_pending_invitation_waits_instead_of_becoming_a_task(db_session):
    _rep, contact, enrollment = await _scene(db_session, sending=False)
    runs = await _runs(db_session, enrollment)
    assert [(r.kind, r.status, r.outcome) for r in runs] == [("linkedin", "skipped", "waiting_accept"), ("linkedin", "skipped", "waiting_accept"), ("email", "waiting", None)]
    assert await db_session.scalar(text("SELECT count(*) FROM tasks WHERE enrollment_id = :e AND title LIKE 'LinkedIn (manual)%'"), {"e": enrollment.id}) == 0
    assert [d.channel for d in (await db_session.scalars(select(OutreachDraftRecord).where(OutreachDraftRecord.contact_id == contact))).all()] == ["email"]


async def test_in_manual_mode_someone_never_invited_or_connected_is_still_manual_and_a_connection_step_is_unchanged(db_session):
    for link in (None, "none", "connected"):
        _rep, _contact, enrollment = await _scene(db_session, sending=False, link=link, steps=[message_step(), email_step(1)])
        assert [(r.status, r.outcome) for r in await _runs(db_session, enrollment)][0] == ("skipped", "manual_task")
    # Connection steps never wait, whatever the link says.
    from tests.gtm.test_gtm_outreach import connect_step

    _rep, _contact, enrollment = await _scene(db_session, sending=False, steps=[connect_step(), email_step(1)])
    assert (await _runs(db_session, enrollment))[0].outcome == "manual_task"


async def test_the_manual_wait_is_one_constant(db_session, monkeypatch):
    monkeypatch.setattr(linkedin_rules, "ACCEPT_WAIT_ENABLED_FOR_MANUAL", False)
    _rep, _contact, enrollment = await _scene(db_session, sending=False)
    assert (await _runs(db_session, enrollment))[0].outcome == "manual_task"


async def test_in_sending_mode_the_wait_is_unchanged(db_session):
    _rep, _contact, enrollment = await _scene(db_session, sending=True, steps=[message_step(), email_step(1)])
    assert [(r.status, r.outcome) for r in await _runs(db_session, enrollment)] == [("skipped", "waiting_accept"), ("waiting", None)]


async def test_an_acceptance_brings_the_first_back_now_and_the_rest_one_by_one_in_order(db_session):
    rep, contact, enrollment = await _scene(db_session, sending=True, steps=[message_step(), message_step(2), message_step(1), email_step(1)])
    event = SendEvent(type="accepted", linkedin_url=URL, at=WORKING.isoformat(), external_id="inv-w")
    await events.take_in(db_session, rep.user_id, [event], WORKING)
    first, second, third, _email = await _runs(db_session, enrollment)
    assert (first.status, first.due_at, first.outcome) == ("waiting", WORKING, None)
    assert [(second.status, second.outcome), (third.status, third.outcome)] == [("skipped", "waiting_accept")] * 2
    # Still to come on the campaign, behind the first.
    view = (await sequence_views.enrollment_view(db_session, enrollment)).runs
    assert [(v.status, v.status_label) for v in view[:3]] == [("waiting", "Waiting on you"), ("waiting", "After the earlier message"), ("waiting", "After the earlier message")]

    later = WORKING + timedelta(days=1)
    await engine.advance(db_session, first, status="done", outcome="sent", at=later)
    second = await db_session.get(RunRecord, second.id, populate_existing=True)
    assert second.status == "waiting" and second.due_at >= later + timedelta(days=1)
    assert (await db_session.get(RunRecord, third.id, populate_existing=True)).status == "skipped"
    assert await db_session.scalar(select(OutreachDraftRecord.id).where(OutreachDraftRecord.run_id == second.id)) is not None

    await engine.advance(db_session, second, status="done", outcome="sent", at=later + timedelta(days=3))
    third = await db_session.get(RunRecord, third.id, populate_existing=True)
    assert third.status == "waiting" and third.due_at >= later + timedelta(days=3)


async def test_without_an_acceptance_an_ending_message_releases_nothing(db_session):
    _rep, _contact, enrollment = await _scene(db_session, sending=True, steps=[message_step(), message_step(1), email_step(1)])
    first, second, _email = await _runs(db_session, enrollment)
    assert await engine.bring_back_waiting(db_session, enrollment, now=WORKING, after=first) is False
    assert (await db_session.get(RunRecord, second.id, populate_existing=True)).outcome == "waiting_accept"


async def _expiry_scene(session, *, sending: bool = True):
    rep, contact, enrollment = await _scene(session, sending=sending, steps=[message_step(), email_step(1)])
    return rep, contact, enrollment, (await _runs(session, enrollment))[0]


async def test_a_message_not_accepted_in_30_days_ends_with_a_note_and_not_before(db_session):
    rep, contact, enrollment, run = await _expiry_scene(db_session)
    assert await not_accepted.expire_waiting(db_session, WORKING + timedelta(days=30)) == 0
    assert (await db_session.get(RunRecord, run.id, populate_existing=True)).outcome == "waiting_accept"
    assert await not_accepted.expire_waiting(db_session, WORKING + timedelta(days=31)) == 1
    ended = await db_session.get(RunRecord, run.id, populate_existing=True)
    assert (ended.status, ended.outcome) == ("skipped", "not_accepted") and ended.done_at == WORKING + timedelta(days=31)
    seen = (await sequence_views.enrollment_view(db_session, enrollment)).runs[0]
    assert (seen.status, seen.status_label) == ("skipped", "Not accepted after 30 days")
    # Once ended it is not counted again, nor does it come back on an acceptance.
    assert await not_accepted.expire_waiting(db_session, WORKING + timedelta(days=40)) == 0
    await events.take_in(db_session, rep.user_id, [SendEvent(type="accepted", linkedin_url=URL, at=WORKING.isoformat(), external_id="late")], WORKING + timedelta(days=41))
    assert (await db_session.get(RunRecord, run.id, populate_existing=True)).outcome == "not_accepted"


async def test_the_oldest_evidence_dates_the_invitation_and_works_in_manual_mode(db_session):
    rep, contact, _enrollment, run = await _expiry_scene(db_session, sending=False)
    # The link was touched recently but Watchtower read the invitation as sent long before.
    db_session.add(LinkedInSeenRecord(id=uuid.uuid4(), rep_user_id=rep.user_id, contact_id=contact, kind="invite", event_on=date(2026, 9, 1), source="watchtower", first_seen_at=WORKING, last_seen_at=WORKING))
    await db_session.flush()
    assert await not_accepted.expire_waiting(db_session, WORKING) == 1
    assert (await db_session.get(RunRecord, run.id, populate_existing=True)).outcome == "not_accepted"


async def test_expiry_leaves_an_accepted_person_alone(db_session):
    rep, contact, _enrollment, run = await _expiry_scene(db_session)
    await linkedin_touch.set_link(db_session, contact, rep.user_id, "connected", WORKING)
    assert await not_accepted.expire_waiting(db_session, WORKING + timedelta(days=90)) == 0
    assert (await db_session.get(RunRecord, run.id, populate_existing=True)).outcome == "waiting_accept"


async def test_the_minute_ends_them_and_an_error_there_never_stops_it(db_session, monkeypatch):
    _rep, _contact, _enrollment, run = await _expiry_scene(db_session)
    result = await tick.run(db_session, WORKING + timedelta(days=31), allowed=False)
    assert result["linkedin_not_accepted"] == 1
    assert (await db_session.get(RunRecord, run.id, populate_existing=True)).outcome == "not_accepted"

    async def boom(*_args):
        raise RuntimeError("expiry broke")

    monkeypatch.setattr(not_accepted, "_expire", boom)
    result = await tick.run(db_session, WORKING + timedelta(days=32), allowed=False)
    assert result["linkedin_not_accepted"] == 0 and "campaigns_released" in result


# By hand, the message waits for the campaign's own connection request too (Rakesh, 14 Nov 2026).


async def _by_hand(session, steps=None, name="Dana"):
    from tests.gtm.test_gtm_outreach import connect_step

    return await _scene(session, sending=False, link=None, steps=steps or [connect_step(), message_step(), email_step(1)], name=name)


async def _task_of(session, run) -> uuid.UUID:
    return (await session.get(RunRecord, run.id, populate_existing=True)).task_id


async def _task_status(session, task_id) -> str:
    return await session.scalar(text("SELECT status FROM tasks WHERE id = :id"), {"id": task_id})


async def test_by_hand_the_message_waits_for_the_campaign_s_own_request_and_only_that_step_waits(db_session):
    _rep, _contact, enrollment = await _by_hand(db_session)
    connect, message, email = await _runs(db_session, enrollment)
    # The request is a task beside the campaign, the message waits on it, and the email after it is already on its way.
    assert [(r.status, r.outcome) for r in (connect, message, email)] == [("skipped", "manual_task"), ("skipped", "waiting_accept"), ("waiting", None)]
    assert message.task_id is None
    seen = (await sequence_views.enrollment_view(db_session, enrollment)).runs[1]
    assert (seen.status, seen.status_label, seen.due_at) == ("waiting", "Waiting for acceptance", None)


async def test_ticking_the_by_hand_request_done_records_a_pending_invitation(db_session):
    from gtm.modules.outreach.models import ContactLinkedInLinkRecord as Link

    rep, contact, enrollment = await _by_hand(db_session)
    connect, message, _email = await _runs(db_session, enrollment)
    assert await engine.complete_task(db_session, connect.task_id) is True
    link = await db_session.scalar(select(Link).where(Link.contact_id == contact, Link.user_id == rep.user_id))
    assert (link.status, link.source) == ("pending", "manual_log")
    # Still waiting: sent is not accepted.
    assert (await db_session.get(RunRecord, message.id, populate_existing=True)).outcome == "waiting_accept"


async def test_an_acceptance_logged_by_hand_brings_the_messages_back_as_tasks_one_by_one_and_counts_nothing(db_session):
    from tests.gtm.test_gtm_outreach import connect_step

    rep, contact, enrollment = await _by_hand(db_session, steps=[connect_step(), message_step(), message_step(1), email_step(1)])
    connect, first, second, _email = await _runs(db_session, enrollment)
    await engine.complete_task(db_session, connect.task_id)
    touches = "SELECT count(*) FROM activities WHERE contact_id = :c AND type = 'linkedin'"
    before = await db_session.scalar(text(touches), {"c": contact})

    assert await events.accepted_by_hand(db_session, contact, WORKING) == 1

    first, second = await db_session.get(RunRecord, first.id, populate_existing=True), await db_session.get(RunRecord, second.id, populate_existing=True)
    # For a rep Watchtower doesn't send for, it's a task beside the campaign with its note written, due now.
    assert (first.status, first.outcome, first.due_at) == ("skipped", "manual_task", WORKING) and await _task_status(db_session, first.task_id) == "open"
    assert await db_session.scalar(select(OutreachDraftRecord.id).where(OutreachDraftRecord.run_id == first.id)) is not None
    assert second.outcome == "waiting_accept"
    assert await db_session.scalar(text(touches), {"c": contact}) == before  # their move, on a person's word: no touch, nothing counted

    # The first one done by hand, the next comes back with its own wait.
    assert await engine.complete_task(db_session, first.task_id) is True
    second = await db_session.get(RunRecord, second.id, populate_existing=True)
    assert second.outcome == "manual_task" and await _task_status(db_session, second.task_id) == "open" and second.due_at > WORKING


async def test_an_acceptance_logged_by_hand_reaches_nobody_with_nothing_waiting(db_session):
    _rep, contact, _enrollment = await _scene(db_session, sending=True, link="connected", steps=[email_step(), email_step(1)])
    assert await events.accepted_by_hand(db_session, contact, WORKING) == 0


async def test_accepted_while_paused_the_message_comes_back_on_resume(db_session):
    rep, contact, enrollment = await _scene(db_session, sending=True, steps=[message_step(), email_step(1)])
    message = (await _runs(db_session, enrollment))[0]
    await engine.pause(db_session, enrollment, until=None, reason="Paused by a test")
    # The acceptance only reaches campaigns in progress.
    await events.take_in(db_session, rep.user_id, [SendEvent(type="accepted", linkedin_url=URL, at=WORKING.isoformat(), external_id="inv-paused")], WORKING)
    assert (await db_session.get(RunRecord, message.id, populate_existing=True)).outcome == "waiting_accept"

    await engine.resume(db_session, enrollment, await engine.settings(db_session))

    back = await db_session.get(RunRecord, message.id, populate_existing=True)
    assert (back.status, back.outcome) == ("waiting", None)
    # Resuming again doesn't bring a second one back in front of it.
    await engine.pause(db_session, enrollment, until=None, reason="Paused by a test")
    await engine.resume(db_session, enrollment, await engine.settings(db_session))
    assert len([r for r in await _runs(db_session, enrollment) if r.kind == "linkedin" and r.status == "waiting"]) == 1


async def test_with_no_invitation_date_the_30_days_run_from_when_the_message_started_waiting(db_session):
    _rep, _contact, enrollment = await _by_hand(db_session)
    message = (await _runs(db_session, enrollment))[1]
    started = message.created_at
    assert await not_accepted.expire_waiting(db_session, started + timedelta(days=29)) == 0
    assert await not_accepted.expire_waiting(db_session, started + timedelta(days=31)) == 1
    assert (await db_session.get(RunRecord, message.id, populate_existing=True)).outcome == "not_accepted"


async def test_expiry_leaves_someone_logged_as_accepted_by_hand_alone(db_session):
    from gtm.modules.prospects.models import ProspectRecord

    _rep, contact, _enrollment, run = await _expiry_scene(db_session)
    (await db_session.get(ProspectRecord, contact)).linkedin_status = "accepted"
    await db_session.flush()
    assert await not_accepted.expire_waiting(db_session, WORKING + timedelta(days=90)) == 0
    assert (await db_session.get(RunRecord, run.id, populate_existing=True)).outcome == "waiting_accept"


async def test_a_watchtower_read_of_a_request_already_on_file_by_hand_counts_no_second_connect(db_session):
    """Tick first, then the read (My Day, 14 Nov): one invitation, one connect."""
    from gtm.modules.linkedin_send import backfill
    from gtm.modules.linkedin_send import settings as linkedin_settings

    rep, contact, enrollment = await _by_hand(db_session)
    connect = (await _runs(db_session, enrollment))[0]
    now = engine.now_utc()
    # What the by-hand log saves five days ago, then the task ticked done.
    await linkedin_touch.log(db_session, contact, rep.user_id, "LinkedIn touch", {"linkedin_action": "sent", "logged_via": "manual"}, now - timedelta(days=5))
    await engine.complete_task(db_session, connect.task_id)
    record = await linkedin_settings.rep_of(db_session, rep.user_id)
    count = "SELECT count(*) FROM activities WHERE contact_id = :c AND type = 'linkedin'"
    before = await db_session.scalar(text(count), {"c": contact})

    assert await backfill.touch(db_session, record, contact, "connect", now.date(), backfill.key_of(rep.user_id, contact, "invite", None), now) is False
    assert await db_session.scalar(text(count), {"c": contact}) == before

    # With nothing on file, the same read does add the touch.
    other_rep, other, _enrollment = await _by_hand(db_session, name="Mo")
    other_record = await linkedin_settings.rep_of(db_session, other_rep.user_id)
    assert await backfill.touch(db_session, other_record, other, "connect", now.date(), backfill.key_of(other_rep.user_id, other, "invite", None), now) is True
