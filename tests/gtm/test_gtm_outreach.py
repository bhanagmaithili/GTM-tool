"""Reviewed campaigns (spec section 21): drafts instead of sends, starting a campaign, room in the day, Studio's words, signal touches, and Review & send."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, text

from gtm.modules.context import service as context_service
from gtm.modules.linkedin_send import settings as linkedin_settings
from gtm.modules.outreach import actions, campaign, capacity, drafter, page, signals
from gtm.modules.outreach import settings as outreach_settings
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.schemas import BulkApprove, DraftEdit, RegenerateDraft, StartCampaign
from gtm.modules.outreach.settings_change import OutreachSettingsChange
from gtm.modules.outreach.system_tasks import tasks
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import actions as sequence_actions
from gtm.modules.sequences import engine, enroll, sending, service, templates, timing
from gtm.modules.sequences.manage import _store
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord, SettingsRecord, StepRecord
from gtm.modules.sequences.schemas import EnrollIn, EnrollOverride, StepIn
from gtm.modules.sourcing import runs
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.sourcing_helpers import FakeStudio, wire_agents

_d = OutreachDraftRecord


def now() -> datetime:
    return utc_now_naive()


@pytest.fixture
def studio() -> FakeStudio:
    return FakeStudio()


async def make_inbox(session, rep: Actor, email: str, *, status: str = "active", started: datetime | None = None, created: datetime | None = None, history: str | None = "100") -> OutreachInboxRecord:
    long_ago = now() - timedelta(days=90)
    inbox = OutreachInboxRecord(
        id=uuid.uuid4(), user_id=rep.user_id, email=email, domain=email.rpartition("@")[2], oauth_refresh_token="refresh-token", oauth_access_token="access-token", oauth_access_expires_at=now() + timedelta(days=60), status=status,
        warmup_started_at=started or long_ago, created_at=created or long_ago, updated_at=long_ago, history_id=history,
    )  # fmt: skip
    session.add(inbox)
    await session.flush()
    return inbox


async def sends_through_watchtower(session, user: uuid.UUID) -> None:
    row = await linkedin_settings.row_of(session)
    row.settings = {**(row.settings or {}), "enabled": True}
    rep = await linkedin_settings.rep_of(session, user)
    rep.enabled, rep.last_poll_at, rep.last_client = True, datetime(2026, 11, 2, 18, 0), "watchtower/0.3.3"
    await session.flush()


async def rep_actor(session, role: str = "ae", *, inboxes: int = 2) -> Actor:
    """A rep whose campaigns can start, because they've inboxes that can send."""
    user = await make_user(session, role=role, name="Ada Rep", email=f"ada.{uuid.uuid4().hex[:6]}@beacon.li")
    # Someone Watchtower doesn't send for does LinkedIn by hand. That has its own tests.
    await sends_through_watchtower(session, user)
    actor = Actor(user_id=user, email="ada@beacon.li", name="Ada Rep", role=role)
    for number in range(inboxes):
        await make_inbox(session, actor, f"ada{number}.{uuid.uuid4().hex[:6]}@trybeacon.co")
    return actor


async def admin_actor(session) -> Actor:
    return await rep_actor(session, role="admin")


async def person(session, rep: Actor, company: uuid.UUID, first: str, *, role: str = "champion", grade: str = "A", **fields: Any) -> uuid.UUID:
    values = {"email": f"{first.lower()}.{uuid.uuid4().hex[:6]}@acme.example", "email_grade": grade, "email_status": "valid", "prospect_status": "ready", "buying_role": role, "linkedin_url": f"https://linkedin.com/in/{first.lower()}-{uuid.uuid4().hex[:6]}", "assigned_to_id": rep.user_id, "timezone": "America/New_York", **fields}
    return await make_prospect(session, company, first_name=first, last_name="Lee", **values)


async def company_for(session, rep: Actor, name: str = "Acme") -> uuid.UUID:
    return await make_account(session, name=name, domain=f"{name.lower()}{uuid.uuid4().hex[:4]}.com", assigned_to_id=rep.user_id)


async def sequence_with(session, actor: Actor, steps: list[StepIn], *, name: str = "Campaign") -> uuid.UUID:
    made = await service.create(session, actor, name=name, template="blank", description=None, shared=True)
    await service.save_draft(session, actor, made.id, steps)
    await service.publish(session, actor, made.id, None)
    return made.id


def email_step(wait: int = 0, **fields: Any) -> StepIn:
    return StepIn(kind="email", wait_amount=wait, goal="Say hello", thread_reply=False, **fields)


def connect_step(wait: int = 0, **fields: Any) -> StepIn:
    return StepIn(kind="linkedin", wait_amount=wait, goal="Connect", linkedin_category="connection", **fields)


def message_step(wait: int = 0, **fields: Any) -> StepIn:
    return StepIn(kind="linkedin", wait_amount=wait, goal="Follow up", linkedin_category="dm", **fields)


def call_step(wait: int = 0) -> StepIn:
    return StepIn(kind="call", wait_amount=wait, title="Call {{first_name}}", notes="Mention the email.")


async def enrolled(session, actor: Actor, sequence_id: uuid.UUID, contact: uuid.UUID) -> EnrollmentRecord:
    result = await enroll.enroll(session, actor, sequence_id, EnrollIn(prospect_ids=[contact]))
    assert result.enrolled + result.queued == 1, result.skipped
    return await session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == contact, EnrollmentRecord.status.in_(("active", "queued"))).execution_options(populate_existing=True))


async def draft_of(session, contact: uuid.UUID, status: str = "draft") -> _d:
    return await session.scalar(select(_d).where(_d.contact_id == contact, _d.status == status).order_by(_d.created_at.desc()).execution_options(populate_existing=True).limit(1))


async def written(session, contact: uuid.UUID, body: str = "Hello there", subject: str | None = "Hi") -> _d:
    draft = await draft_of(session, contact)
    draft.body, draft.generated_body, draft.generated_at, draft.subject = body, body, now(), subject
    await session.flush()
    return draft


async def set_slot(session, studio_id: str | None = "wf-drafter") -> None:
    slot = await session.get(StudioJobSlotRecord, "outreach_drafter")
    slot.studio_id, slot.enabled = studio_id, True
    await session.flush()
    await wire_agents(session)


async def open_tasks(session, action: str) -> list[Any]:
    return list((await session.execute(select(tasks).where(tasks.c.recommended_action == action, tasks.c.status == "open"))).all())


async def test_beacon_19_day_is_seeded_live_with_the_specs_ten_steps(db_session):
    admin = await admin_actor(db_session)
    sequence = await outreach_settings.default_sequence(db_session, admin)
    assert sequence.reviewed and sequence.shared and sequence.status == "active" and sequence.name == "Beacon 19-day"
    steps = (await db_session.scalars(select(StepRecord).where(StepRecord.version_id == sequence.current_version_id).order_by(StepRecord.order))).all()
    assert [step.kind for step in steps] == ["linkedin", "email", "call", "linkedin", "email", "call", "linkedin", "email", "call", "email"]
    day, days = 1, []
    for step in steps:
        day += step.wait_amount
        days.append(day)
    assert days == [1, 1, 2, 3, 5, 7, 9, 12, 15, 19]
    assert steps[0].linkedin_category == "connection" and steps[3].condition == "linkedin_connected" and steps[6].condition == "linkedin_connected"
    assert [(step.thread_reply) for step in steps if step.kind == "email"] == [False, True, False, True]
    assert all(step.ai_draft for step in steps if step.kind != "call") and all(step.email_mode == "review" for step in steps if step.kind == "email")
    assert (await outreach_settings.default_sequence(db_session, admin)).id == sequence.id


async def test_a_campaign_makes_a_draft_and_never_sends_on_its_own(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    enrollment = await enrolled(db_session, rep, sequence, contact)

    run = await db_session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id))
    draft = await draft_of(db_session, contact)
    assert run.status == "waiting" and run.task_id is None
    assert draft.channel == "email" and draft.body is None and draft.thread == "new" and draft.run_id == run.id and draft.send_via == "gmail_api"
    assert "no thanks" in draft.ps_line
    run.due_at = now() - timedelta(days=1)
    await db_session.flush()
    assert await sending.claim_due(db_session) == []
    with pytest.raises(Unprocessable, match="Review & send"):
        await sequence_actions.send(db_session, rep, run.id)
    with pytest.raises(Unprocessable, match="Review & send"):
        await sequence_actions.edit(db_session, rep, run.id, type("Edit", (), {"subject": "x", "body": "y"})())


async def test_a_step_with_its_own_words_arrives_written_and_a_later_email_replies_in_the_thread(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep, "Globex")
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [
        StepIn(kind="email", ai_draft=False, thread_reply=False, subject="About {{company}}", body="Hi {{first_name}}"), StepIn(kind="email", ai_draft=False, thread_reply=True, wait_amount=1, body="Following up"),
    ])  # fmt: skip
    await enrolled(db_session, rep, sequence, contact)
    first = await draft_of(db_session, contact)
    assert first.subject == "About Globex" and first.body == "Hi Dana" and first.thread == "new" and first.generated_body == "Hi Dana"
    await actions.skip(db_session, rep, first.id, now())
    second = await draft_of(db_session, contact)
    assert second.subject is None and second.thread == "reply" and "Following up" in second.body


async def test_a_call_step_is_a_task_with_a_card_and_logging_it_moves_on(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana", phone="+15550100", linkedin_status="connected")
    sequence = await sequence_with(db_session, rep, [call_step(), message_step(1)])
    enrollment = await enrolled(db_session, rep, sequence, contact)
    draft = await draft_of(db_session, contact)
    run = await db_session.get(RunRecord, draft.run_id)
    assert draft.channel == "call_task" and run.task_id is not None
    with pytest.raises(Unprocessable, match="call screen"):
        await actions.approve(db_session, rep, draft.id, now())

    assert await engine.complete_task(db_session, run.task_id, contact_id=contact) is True
    await db_session.flush()
    await db_session.refresh(draft)
    assert draft.status == "sent" and draft.sent_at is not None
    next_draft = await draft_of(db_session, contact)
    assert next_draft.channel == "linkedin_message" and enrollment.current_step == 2
    assert (await db_session.get(RunRecord, next_draft.run_id)).task_id is None


async def test_assignment_raises_one_task_with_the_buyer_and_champion_ticked(db_session):
    rep = await rep_actor(db_session)
    await outreach_settings.default_sequence(db_session, await admin_actor(db_session))
    company = await company_for(db_session, rep)
    buyer = await person(db_session, rep, company, "Bea", role="economic_buyer", rank=1)
    champion = await person(db_session, rep, company, "Cam", role="champion", rank=2)
    signer = await person(db_session, rep, company, "Sam", role="signer", rank=3)
    await person(db_session, rep, company, "Pen", role="signer", prospect_status="pending_review")
    row = SourcingAccountRecord(section="sales", motion="M1", domain="acme.com", company_name="Acme", status="assigned", company_id=company, assigned_ae_id=rep.user_id, research={}, research_history=[], routing_notes=[], review_loop_state="none")
    db_session.add(row)
    await db_session.flush()

    await campaign.on_assigned(db_session, row, now())
    await campaign.on_assigned(db_session, row, now())
    assert len(await open_tasks(db_session, "start_campaign")) == 1

    starts, _ = await campaign.starts_for(db_session, rep, rep.user_id)
    assert starts[0].company_name == "Acme" and starts[0].template.name == "Beacon 19-day"
    assert [(item.name, item.ticked) for item in starts[0].contacts] == [("Bea Lee", True), ("Cam Lee", True), ("Sam Lee", False)]

    result = await campaign.start(db_session, rep, starts[0].task_id, StartCampaign(contact_ids=[buyer, champion]), now())
    assert result.enrolled == 2 and result.queued == 0
    assert await open_tasks(db_session, "start_campaign") == []
    assert await draft_of(db_session, buyer) is not None and await draft_of(db_session, signer) is None
    assert (await draft_of(db_session, buyer)).channel == "linkedin_connect"


async def test_only_the_rep_or_an_admin_starts_it(db_session):
    rep = await rep_actor(db_session)
    other = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    row = SourcingAccountRecord(section="sales", motion="M1", domain="acme.com", company_name="Acme", status="assigned", company_id=company, assigned_ae_id=rep.user_id, research={}, research_history=[], routing_notes=[], review_loop_state="none")
    db_session.add(row)
    await db_session.flush()
    await campaign.on_assigned(db_session, row, now())
    task = (await open_tasks(db_session, "start_campaign"))[0]
    with pytest.raises(Forbidden):
        await campaign.start(db_session, other, task.id, StartCampaign(contact_ids=[contact]), now())
    await campaign.dismiss_start(db_session, rep, task.id, now())
    with pytest.raises(NotFound):
        await campaign.dismiss_start(db_session, rep, task.id, now())


async def test_who_cant_join_says_why_and_a_bad_address_only_costs_the_email_steps(db_session):
    rep = await rep_actor(db_session)
    sequence = await sequence_with(db_session, rep, [email_step(), message_step(1)])
    company = await company_for(db_session, rep)
    dnc = await person(db_session, rep, company, "Do", do_not_contact=True)
    bounced = await person(db_session, rep, company, "Bo", email_status="bounced", linkedin_status="connected")
    weak = await person(db_session, rep, company, "Wei", grade="C")
    late_company = await company_for(db_session, rep, "Late")
    in_late = await person(db_session, rep, late_company, "Lee")
    await make_deal(db_session, late_company, name="Late - Beacon", stage="commercial_negotiation", assigned_to_id=rep.user_id)

    found = {check.prospect_id: check for check in await enroll.check(db_session, rep, sequence, [dnc, bounced, weak, in_late])}
    assert not found[dnc].ok and "do not contact" in found[dnc].reason
    assert not found[in_late].ok and "late stage" in found[in_late].reason
    assert found[bounced].ok and "email steps are skipped" in found[bounced].note
    assert found[weak].ok and "email steps are skipped" in found[weak].note

    enrollment = await enrolled(db_session, rep, sequence, bounced)
    runs_of = (await db_session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id).order_by(RunRecord.step_number))).all()
    assert [(run.kind, run.status, run.outcome) for run in runs_of] == [("email", "skipped", "no_usable_email"), ("linkedin", "waiting", None)]


async def test_one_open_enrollment_at_a_time(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    first = await sequence_with(db_session, rep, [email_step()], name="One")
    second = await sequence_with(db_session, rep, [email_step()], name="Two")
    await enrolled(db_session, rep, first, contact)
    result = await enroll.enroll(db_session, rep, second, EnrollIn(prospect_ids=[contact]))
    assert result.enrolled == 0 and "Already in" in result.skipped[0].reason


async def test_each_reps_line_is_worked_on_its_own_and_in_pages(db_session, monkeypatch):
    """One rep's full day or long line never crowds another's out of the minute: both reps' waiting people start once tomorrow has room, a page at a time."""
    monkeypatch.setattr(campaign, "PAGE", 1)
    reps = []
    for _ in range(2):
        rep = await rep_actor(db_session, inboxes=1)
        await _store(db_session, rep, {"outreach": {"inboxes_per_rep": 1, "inbox_cap": 2}})
        sequence = await sequence_with(db_session, rep, [email_step()])
        company = await company_for(db_session, rep)
        people = [await person(db_session, rep, company, name) for name in ("One", "Two", "Three", "Four")]
        result = await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=people))
        assert result.enrolled == 2 and result.queued == 2
        reps.append(rep)
    assert await campaign.release_queued(db_session, now()) == 0  # both days are full
    tomorrow = now() + timedelta(days=1)
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due"), {"due": tomorrow + timedelta(days=5)})  # their first emails are well out of tomorrow
    assert await campaign.release_queued(db_session, tomorrow) == 4  # two from each line, not four from the first
    for rep in reps:
        assert await db_session.scalar(select(func.count()).select_from(EnrollmentRecord).where(EnrollmentRecord.sender_id == rep.user_id, EnrollmentRecord.status == "queued")) == 0


async def test_starts_at_the_day_roll_never_pass_the_room_even_as_earlier_starts_finish(db_session):
    """11 Nov: 34 people started against a cap of 25 in one minute at the roll. A start keeps its place in today's count after it finishes, and one with nothing to send takes none."""
    rep = await rep_actor(db_session, inboxes=1)
    await _store(db_session, rep, {"outreach": {"inboxes_per_rep": 1, "inbox_cap": 3}})
    sequence = await sequence_with(db_session, rep, [email_step()])
    company = await company_for(db_session, rep)
    people = [await person(db_session, rep, company, f"P{number}") for number in range(9)]
    result = await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=people))
    assert result.enrolled == 3 and result.queued == 6
    conf = await engine.settings(db_session)
    roll = timing.day_start(now() + timedelta(days=1), timing.zone(conf.get("workspace_timezone"))) + timedelta(seconds=18)
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due"), {"due": roll + timedelta(days=5)})  # the first three have nothing left today
    assert await campaign.release_queued(db_session, roll) == 3  # the day's three, not six
    # Their one-step campaigns finish once the email is out, a minute later: they still count for the day.
    await db_session.execute(text("UPDATE enrollments SET status = 'completed' WHERE enrolled_at >= :since"), {"since": roll})
    assert await capacity.room_today(db_session, rep.user_id, conf, roll + timedelta(minutes=1)) == 0
    assert await campaign.release_queued(db_session, roll + timedelta(minutes=1)) == 0
    left = await db_session.scalar(select(func.count()).select_from(EnrollmentRecord).where(EnrollmentRecord.status == "queued"))
    assert left == 3


async def test_one_pass_starts_exactly_the_room_even_with_many_waiting(db_session):
    """Each start's first run is made and flushed inside the pass, before the next person's room check, so the pass stops at the room."""
    rep = await rep_actor(db_session, inboxes=1)
    await _store(db_session, rep, {"outreach": {"inboxes_per_rep": 1, "inbox_cap": 2}})
    sequence = await sequence_with(db_session, rep, [email_step()])
    company = await company_for(db_session, rep)
    people = [await person(db_session, rep, company, f"P{number}") for number in range(7)]
    result = await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=people))
    assert result.enrolled == 2 and result.queued == 5
    conf = await engine.settings(db_session)
    tomorrow = now() + timedelta(days=1)
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due"), {"due": tomorrow + timedelta(days=5)})
    assert await campaign.release_queued(db_session, tomorrow) == 2
    assert await db_session.scalar(select(func.count()).select_from(EnrollmentRecord).where(EnrollmentRecord.status == "queued")) == 3
    assert await campaign.release_queued(db_session, tomorrow) == 0  # and the same minute again starts nobody
    assert await capacity.room_today(db_session, rep.user_id, conf, tomorrow) == 0


async def test_a_follow_up_sent_today_keeps_its_place_so_no_new_person_takes_it(db_session):
    """11 Nov: Will started 36 against a cap of 25. Each follow-up that went out left the count of what's due and opened a place for a new person."""
    rep = await rep_actor(db_session, inboxes=1)
    await _store(db_session, rep, {"outreach": {"inboxes_per_rep": 1, "inbox_cap": 3}})
    sequence = await sequence_with(db_session, rep, [email_step()])
    company = await company_for(db_session, rep)
    people = [await person(db_session, rep, company, f"P{number}") for number in range(3)]
    await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=people))
    conf = await engine.settings(db_session)
    tomorrow = now() + timedelta(days=1)
    noon = timing.day_start(tomorrow, timing.zone(conf.get("workspace_timezone"))) + timedelta(hours=12)
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due"), {"due": noon})  # all three are follow-ups due tomorrow
    assert await capacity.room_today(db_session, rep.user_id, conf, noon) == 0
    await db_session.execute(text("UPDATE sequence_step_runs SET status = 'done', done_at = :at WHERE id = (SELECT id FROM sequence_step_runs LIMIT 1)"), {"at": noon})
    assert await capacity.room_today(db_session, rep.user_id, conf, noon) == 0  # one went out: its place is still taken


async def test_starting_people_for_a_rep_takes_that_reps_lock_until_the_transaction_ends(db_session):
    """The minute's release and the Monday drafts each take it, so one never counts a rep's starts while the other is still making them."""
    rep = await rep_actor(db_session, inboxes=1)
    held = "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()"
    before = await db_session.scalar(text(held))
    await capacity.lock_rep(db_session, rep.user_id)
    await capacity.lock_rep(db_session, rep.user_id)  # the same transaction can take it again
    assert await db_session.scalar(text(held)) == before + 1
    assert await campaign.release_queued(db_session, now()) == 0  # nothing waiting: it works


async def test_new_people_wait_for_room_and_follow_ups_go_first(db_session):
    rep = await rep_actor(db_session, inboxes=1)
    await _store(db_session, rep, {"outreach": {"inboxes_per_rep": 1, "inbox_cap": 2}})
    sequence = await sequence_with(db_session, rep, [email_step()])
    company = await company_for(db_session, rep)
    people = [await person(db_session, rep, company, name) for name in ("One", "Two", "Three")]

    result = await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=people))
    assert result.enrolled == 2 and result.queued == 1
    queued = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.status == "queued"))
    assert queued.contact_id == people[2] and await draft_of(db_session, people[2]) is None
    assert await campaign.release_queued(db_session, now()) == 0

    # Tomorrow, one follow-up of theirs is due from earlier: it takes one of the two places, and the waiting one takes the other.
    tomorrow = now() + timedelta(days=1)
    # Two's first email lands in the next sending window, which can be tomorrow, depending on when this runs. Moved out of the way, so tomorrow only has the one.
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due WHERE enrollment_id IN (SELECT id FROM enrollments WHERE contact_id = :two)"), {"due": tomorrow + timedelta(days=5), "two": people[1]})
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due WHERE enrollment_id IN (SELECT id FROM enrollments WHERE contact_id = :one)"), {"due": tomorrow, "one": people[0]})
    assert await capacity.room_today(db_session, rep.user_id, await engine.settings(db_session), tomorrow) == 1
    assert await campaign.release_queued(db_session, tomorrow) == 1
    await db_session.refresh(queued)
    assert queued.status == "active" and await draft_of(db_session, people[2]) is not None


async def test_a_new_person_limit_holds_even_with_room(db_session):
    rep = await rep_actor(db_session)
    await _store(db_session, rep, {"outreach": {"inboxes_per_rep": 2, "inbox_cap": 30, "new_per_day": 1}})
    sequence = await sequence_with(db_session, rep, [email_step()])
    company = await company_for(db_session, rep)
    result = await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=[await person(db_session, rep, company, "One"), await person(db_session, rep, company, "Two")]))
    assert result.enrolled == 1 and result.queued == 1


async def test_someone_waiting_can_leave_and_a_stop_reason_ends_them(db_session):
    rep = await rep_actor(db_session, inboxes=1)
    await _store(db_session, rep, {"outreach": {"inboxes_per_rep": 1, "inbox_cap": 1}})
    sequence = await sequence_with(db_session, rep, [email_step()])
    company = await company_for(db_session, rep)
    first, second = await person(db_session, rep, company, "One"), await person(db_session, rep, company, "Two")
    await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=[first, second]))
    waiting = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.status == "queued"))
    contact = await db_session.get(ProspectRecord, second)
    contact.do_not_contact = True
    # First's email lands in the next sending window, which can be tomorrow, depending on when this runs, and that would leave no room to look at who's waiting.
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due WHERE enrollment_id IN (SELECT id FROM enrollments WHERE contact_id = :first)"), {"due": now() + timedelta(days=6), "first": first})
    await db_session.flush()
    assert await campaign.release_queued(db_session, now() + timedelta(days=1)) == 0
    await db_session.refresh(waiting)
    assert waiting.status == "stopped" and waiting.stop_reason == "do_not_contact"


async def test_a_sequence_that_sends_on_its_own_finishes_but_takes_nobody_new(db_session):
    rep = await rep_actor(db_session)
    made = await service.create(db_session, rep, name="Old", template="blank", description=None, shared=True)
    sequence = await db_session.get(SequenceRecord, made.id)
    sequence.reviewed = False
    await db_session.flush()
    await service.save_draft(db_session, rep, made.id, [StepIn(kind="email", email_mode="auto", subject="Hi", body="Hello", ai_draft=False)])
    await service.publish(db_session, rep, made.id, None)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    detail = await service.detail(db_session, rep, made.id)
    assert detail.closed_to_new is True and detail.reviewed is False
    with pytest.raises(Unprocessable, match="nobody new"):
        await enroll.enroll(db_session, rep, made.id, EnrollIn(prospect_ids=[contact]))
    copy = await service.create(db_session, rep, name="New", template="enterprise_outbound", description=None, shared=True)
    assert copy.reviewed is True and copy.closed_to_new is False
    assert all(step.email_mode == "review" for step in copy.steps if step.kind == "email")


async def test_a_reviewed_sequence_cant_hand_off_to_instantly(db_session):
    rep = await rep_actor(db_session)
    made = await service.create(db_session, rep, name="New", template="blank", description=None, shared=True)
    with pytest.raises(Unprocessable, match="Instantly"):
        await service.save_draft(db_session, rep, made.id, [StepIn(kind="instantly", instantly_campaign_id="x")])


async def drafter_scene(session) -> tuple[Actor, uuid.UUID, _d]:
    rep = await rep_actor(session)
    await set_slot(session)
    company = await company_for(session, rep)
    contact = await person(session, rep, company, "Dana", why_this_person="Runs services")
    sequence = await sequence_with(session, rep, [email_step()])
    await enrolled(session, rep, sequence, contact)
    return rep, contact, await draft_of(session, contact)


def soon() -> datetime:
    return now() + timedelta(days=5)


async def test_drafts_due_now_are_written_and_what_studio_is_told(db_session, studio, monkeypatch):
    rep, contact, draft = await drafter_scene(db_session)
    monkeypatch.setattr(runs, "schedule_allowed", lambda: True)
    assert await drafter.plan(db_session, soon(), allowed=True) == 1
    await db_session.refresh(draft)
    assert draft.drafting_run_id is not None
    assert await drafter.plan(db_session, soon(), allowed=True) == 0

    await runs.tick(db_session, studio, soon())
    workflow, payload = studio.started[-1]
    assert workflow == "wf-drafter" and payload["mode"] == "batch" and payload["batch_size"] == 1 and payload["rep_id"] == str(rep.user_id)
    data = json.loads(payload["data"])
    item = data["items"][0]
    assert item["draft_id"] == str(draft.id) and item["goal"] == "Say hello" and item["channel"] == "email" and item["thread"] == "new" and item["prompt_key"] == "email_new" and "60-120 words" in item["team_prompt"]
    assert item["context"]["contact"]["why_this_person"] == "Runs services" and data["rep"]["name"] == "Ada Rep" and data["rep_style_examples"] == []

    run = await db_session.get(StudioRunRecord, draft.drafting_run_id)
    studio.finish(run.execution_id, {"drafts": [{"draft_id": str(draft.id), "subject": "Quick question", "body": "Hello Dana", "inputs": {"signal_ids": ["s1"]}}]})
    await runs.tick(db_session, studio, soon() + timedelta(minutes=1))
    await db_session.refresh(draft)
    assert draft.body == draft.generated_body == "Hello Dana\n\nBest,\nAda" and draft.subject == "Quick question" and draft.drafting_run_id is None and draft.inputs == {"signal_ids": ["s1"]} and draft.generated_at is not None


@pytest.mark.parametrize("has_slot,allowed", [(False, True), (True, False)])
async def test_nothing_is_written_until_the_slot_is_set_up_and_this_environment_may_run_it(db_session, has_slot, allowed):
    _, _, draft = await drafter_scene(db_session)
    await set_slot(db_session, "wf" if has_slot else None)
    assert await drafter.plan(db_session, soon(), allowed=allowed) == 0
    await db_session.refresh(draft)
    assert draft.drafting_run_id is None


async def test_the_nightly_batch_reaches_a_day_ahead_and_runs_once(db_session):
    rep, contact, draft = await drafter_scene(db_session)
    run = await db_session.get(RunRecord, draft.run_id)
    first_thing = datetime(2030, 1, 7, 2, 0)  # After 01:00 UTC, the local test workspace's zone.
    run.due_at = first_thing + timedelta(hours=20)
    await db_session.flush()
    await outreach_settings.save_state(db_session, {"last_batch_on": "2030-01-07"})
    assert await drafter.plan(db_session, first_thing, allowed=True) == 0
    await outreach_settings.save_state(db_session, {"last_batch_on": "2030-01-06"})
    assert await drafter.plan(db_session, first_thing, allowed=True) == 1
    assert (await outreach_settings.state_of(db_session))["last_batch_on"] == "2030-01-07"


async def test_nothing_is_written_for_someone_in_cool_down_until_it_ends(db_session):
    _, contact, _ = await drafter_scene(db_session)
    await db_session.execute(text("UPDATE contacts SET cooldown_until = :until WHERE id = :id"), {"until": (soon() + timedelta(days=10)).date(), "id": contact})
    assert await drafter.plan(db_session, soon(), allowed=True) == 0
    assert await drafter.plan(db_session, soon() + timedelta(days=11), allowed=True) == 1


async def test_someone_added_past_a_cool_down_gets_their_first_draft_and_nobody_elses_cool_down_changes(db_session):
    # Dana joined before her cool-down began, so nobody overrode anything for her.
    rep, dana, danas_draft = await drafter_scene(db_session)
    until = (soon() + timedelta(days=10)).date()
    await db_session.execute(text("UPDATE contacts SET cooldown_until = :until WHERE id = :id"), {"until": until, "id": dana})
    ola = await person(db_session, rep, await company_for(db_session, rep, "Bravo"), "Ola", cooldown_until=until)
    sequence = await sequence_with(db_session, rep, [email_step()], name="Second")

    refused = await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=[ola]))
    assert refused.enrolled == 0 and "cool-down" in refused.skipped[0].reason
    added = await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=[ola], overrides=[EnrollOverride(prospect_id=ola, reason="They asked us to write back")]))
    assert added.enrolled == 1, added.skipped
    olas_draft = await draft_of(db_session, ola)

    assert await drafter.plan(db_session, soon(), allowed=True) == 1
    await db_session.refresh(olas_draft)
    await db_session.refresh(danas_draft)
    assert olas_draft.drafting_run_id is not None and danas_draft.drafting_run_id is None
    run = await db_session.get(StudioRunRecord, olas_draft.drafting_run_id)
    assert run.request["draft_ids"] == [str(olas_draft.id)]
    kept = (await db_session.execute(text("SELECT cooldown_until FROM contacts WHERE id = ANY(:ids)"), {"ids": [dana, ola]})).scalars().all()
    assert kept == [until, until]


async def test_with_watchtower_off_a_linkedin_step_is_a_manual_task_beside_the_campaign(db_session):
    rep = await rep_actor(db_session)
    await db_session.execute(text("UPDATE linkedin_send_rep SET enabled = false WHERE user_id = :id"), {"id": rep.user_id})
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [connect_step(), message_step(1), email_step(1)])
    enrollment = await enrolled(db_session, rep, sequence, contact)
    # The email's waiting straight away. The LinkedIn steps don't hold it up, or a rep with no sender would have no drafts.
    assert await db_session.scalar(text("SELECT count(*) FROM outreach_draft WHERE contact_id = :c AND channel = 'email' AND status = 'draft'"), {"c": contact}) == 1
    runs_of = (await db_session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id).order_by(RunRecord.step_number))).all()
    assert [(run.kind, run.status, run.outcome) for run in runs_of] == [("linkedin", "skipped", "manual_task"), ("linkedin", "skipped", "manual_task"), ("email", "waiting", None)]
    titles = (await db_session.execute(text("SELECT title, status FROM tasks WHERE enrollment_id = :id"), {"id": enrollment.id})).all()
    assert [(row.title, row.status) for row in titles] == [("LinkedIn (manual): Dana Lee", "open"), ("LinkedIn (manual): Dana Lee", "open")]

    # Someone can do those whenever they get to them, and pausing the campaign takes them off their day.
    # Each still gets its note written, for them to copy across.
    assert await db_session.scalar(text("SELECT count(*) FROM outreach_draft WHERE contact_id = :c AND channel LIKE 'linkedin%'"), {"c": contact}) == 2
    await engine.pause(db_session, enrollment, until=None, reason="Test")
    assert await db_session.scalar(text("SELECT count(*) FROM tasks WHERE enrollment_id = :id AND status = 'open'"), {"id": enrollment.id}) == 0


async def test_history_keeps_someone_out_of_a_new_campaign(db_session):
    rep = await rep_actor(db_session, "ae")
    company = await company_for(db_session, rep)
    cooling = await person(db_session, rep, company, "Cool")
    warm = await person(db_session, rep, company, "Warm")
    clear = await person(db_session, rep, company, "Clear")
    await db_session.execute(text("UPDATE contacts SET cooldown_until = :until WHERE id = :id"), {"until": (now() + timedelta(days=10)).date(), "id": cooling})
    await db_session.execute(text("UPDATE contacts SET history_outcome = 'replied_positive', last_touched_at = :at WHERE id = :id"), {"at": now() - timedelta(days=20), "id": warm})
    sequence = await sequence_with(db_session, rep, [email_step()])
    found = {item.prospect_id: item for item in await enroll.check(db_session, rep, sequence, [cooling, warm, clear])}
    assert not found[cooling].ok and "cool-down" in found[cooling].reason
    assert not found[warm].ok and "follow up personally" in found[warm].reason
    assert found[clear].ok


async def test_a_batch_waits_while_the_account_is_being_rechecked(db_session):
    _, _, draft = await drafter_scene(db_session)
    db_session.add(StudioRunRecord(id=uuid.uuid4(), job_slot="prospecting", status="running", is_test=False, counts={}, skipped=[], request={"mode": "reverify", "company_id": str(draft.account_company_id)}))
    await db_session.flush()
    assert await drafter.plan(db_session, soon(), allowed=True) == 0


async def test_a_draft_a_rep_edited_isnt_overwritten_unless_they_asked(db_session, studio):
    rep, contact, draft = await drafter_scene(db_session)
    await drafter.plan(db_session, soon(), allowed=True)
    await runs.tick(db_session, studio, soon())
    await db_session.refresh(draft)
    run = await db_session.get(StudioRunRecord, draft.drafting_run_id)
    draft.body, draft.edited = "My own words", True
    await db_session.flush()
    studio.finish(run.execution_id, {"drafts": [{"draft_id": str(draft.id), "body": "Studio's words", "subject": "S"}]})
    await runs.tick(db_session, studio, soon() + timedelta(minutes=1))
    await db_session.refresh(draft)
    assert draft.body == "My own words" and draft.drafting_run_id is None

    card = await actions.regenerate(db_session, rep, draft.id, RegenerateDraft(instruction="shorter"), now())
    assert card.drafting is True
    with pytest.raises(Conflict, match="already"):
        await actions.regenerate(db_session, rep, draft.id, RegenerateDraft(), now())
    await db_session.refresh(draft)
    await runs.tick(db_session, studio, soon() + timedelta(minutes=2))
    _, payload = studio.started[-1]
    assert payload["mode"] == "single" and payload["instruction"] == "shorter"
    await db_session.refresh(draft)
    run = await db_session.get(StudioRunRecord, draft.drafting_run_id)
    studio.finish(run.execution_id, {"drafts": [{"draft_id": str(draft.id), "body": "Shorter words", "subject": "S"}]})
    await runs.tick(db_session, studio, soon() + timedelta(minutes=3))
    await db_session.refresh(draft)
    assert "Shorter words" in draft.body and draft.edited is False and draft.edit_distance is None


async def test_when_studio_fails_the_card_says_so_and_a_rep_can_write_their_own(db_session, studio):
    rep, contact, draft = await drafter_scene(db_session)
    # Mid-morning in the workspace's time zone (UTC 17:00), never past the nightly batch hour, whenever the test runs (it flaked near 5 PM PST).
    at = datetime.combine(soon().date(), time(17))
    await drafter.plan(db_session, at, allowed=True)
    await runs.tick(db_session, studio, at)
    await db_session.refresh(draft)
    run = await db_session.get(StudioRunRecord, draft.drafting_run_id)
    studio.finish(run.execution_id, {}, status="failed")
    await runs.tick(db_session, studio, at + timedelta(minutes=1))
    await db_session.refresh(draft)
    assert draft.error and draft.drafting_run_id is None and draft.body is None
    assert await drafter.plan(db_session, at + timedelta(minutes=2), allowed=True) == 0  # Not again until tonight.
    card = await actions.edit(db_session, rep, draft.id, DraftEdit(subject="Mine", body="My own"), now())
    assert card.error is None and card.edited is True


async def test_when_the_agent_declines_the_card_says_what_it_needs(db_session, studio):
    _, _, draft = await drafter_scene(db_session)
    await drafter.plan(db_session, soon(), allowed=True)
    await runs.tick(db_session, studio, soon())
    await db_session.refresh(draft)
    run = await db_session.get(StudioRunRecord, draft.drafting_run_id)
    studio.finish(run.execution_id, {"drafts": [{"draft_id": str(draft.id), "body": "", "needs_rep_input": True, "reason": "Please give a recent account signal."}]})
    await runs.tick(db_session, studio, soon() + timedelta(minutes=1))
    await db_session.refresh(draft)
    assert draft.error == "Not written: Please give a recent account signal." and draft.body is None


async def test_the_drafter_is_given_beacons_facts_and_proof_points(db_session, studio):
    await drafter_scene(db_session)
    await drafter.plan(db_session, soon(), allowed=True)
    await runs.tick(db_session, studio, soon())
    _, payload = studio.started[-1]
    data = json.loads(payload["data"])
    assert "beacon_facts" in data and "proof_points" in data


async def test_regenerate_says_when_studio_isnt_set_up(db_session):
    rep, _, draft = await drafter_scene(db_session)
    await set_slot(db_session, None)
    with pytest.raises(Conflict, match="no agent ID"):
        await actions.regenerate(db_session, rep, draft.id, RegenerateDraft(), now())


async def test_the_drafter_learns_from_a_reps_edits(db_session):
    rep, contact, draft = await drafter_scene(db_session)
    draft.generated_body, draft.body, draft.subject = "Before", "Before", "Hi"
    await db_session.flush()
    await actions.edit(db_session, rep, draft.id, DraftEdit(subject="Hi", body="After, in my voice"), now())
    await actions.approve(db_session, rep, draft.id, now())
    assert await drafter._style_examples(db_session, rep.user_id) == [{"channel": "email", "before": "Before", "after": "After, in my voice"}]


async def test_approving_checks_what_would_go_out(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, contact)
    draft = await draft_of(db_session, contact)

    with pytest.raises(Unprocessable, match="nothing to send"):
        await actions.approve(db_session, rep, draft.id, now())
    await written(db_session, contact, subject=None)
    with pytest.raises(Unprocessable, match="needs a subject"):
        await actions.approve(db_session, rep, draft.id, now())
    await written(db_session, contact)
    row = await db_session.get(ProspectRecord, contact)
    row.email_grade = "C"
    await db_session.flush()
    with pytest.raises(Unprocessable, match="graded A or B"):
        await actions.approve(db_session, rep, draft.id, now())
    row.email_grade = "A"
    await db_session.flush()

    card = await actions.approve(db_session, rep, draft.id, now())
    assert card.status == "approved" and card.approved_at is not None and card.opened is True
    await db_session.refresh(draft)
    assert draft.approved_by == rep.user_id and (await db_session.get(RunRecord, draft.run_id)).status == "waiting"
    with pytest.raises(Unprocessable, match="isn't waiting"):
        await actions.approve(db_session, rep, draft.id, now())
    with pytest.raises(Unprocessable, match="waiting for review"):
        await actions.edit(db_session, rep, draft.id, DraftEdit(subject="x", body="y"), now())
    undone = await actions.unapprove(db_session, rep, draft.id, now())
    assert undone.status == "draft" and undone.approved_at is None


async def test_a_connection_note_can_be_empty_but_not_long(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [connect_step()])
    await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact, body="x" * 200, subject=None)
    with pytest.raises(Unprocessable, match="under 200"):
        await actions.approve(db_session, rep, draft.id, now())
    draft.body = ""
    await db_session.flush()
    assert (await actions.approve(db_session, rep, draft.id, now())).status == "approved"


async def test_editing_records_how_much_changed(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact, body="Hello there")
    await actions.edit(db_session, rep, draft.id, DraftEdit(subject="Hi", body="Hello there, Dana"), now())
    await db_session.refresh(draft)
    assert draft.edited is True and draft.edit_distance == 6 and draft.generated_body == "Hello there"
    await actions.edit(db_session, rep, draft.id, DraftEdit(subject="Hi", body="Hello there"), now())
    await db_session.refresh(draft)
    assert draft.edited is False and draft.edit_distance is None


async def test_bulk_approve_needs_every_card_opened_and_one_step_type(db_session):
    rep = await rep_actor(db_session)
    sequence = await sequence_with(db_session, rep, [email_step()])
    linkedin = await sequence_with(db_session, rep, [message_step()], name="LinkedIn")
    company = await company_for(db_session, rep)
    opened, unopened, messaged = await person(db_session, rep, company, "One"), await person(db_session, rep, company, "Two"), await person(db_session, rep, company, "Three", linkedin_status="connected")
    await enrolled(db_session, rep, sequence, opened)
    await enrolled(db_session, rep, sequence, unopened)
    await enrolled(db_session, rep, linkedin, messaged)
    first, second, third = await written(db_session, opened), await written(db_session, unopened), await written(db_session, messaged, subject=None)
    with pytest.raises(Unprocessable, match="one step type"):
        await actions.bulk_approve(db_session, rep, BulkApprove(ids=[first.id, third.id]), now())
    detail = await actions.open_draft(db_session, rep, first.id, now())
    assert detail.card.opened is True

    result = await actions.bulk_approve(db_session, rep, BulkApprove(ids=[first.id, second.id]), now())
    assert result.approved == 1 and [(item.id, item.reason) for item in result.skipped] == [(second.id, "Open it first.")]


async def test_only_their_rep_or_an_admin_touches_a_draft(db_session):
    rep = await rep_actor(db_session)
    other = await rep_actor(db_session)
    admin = await admin_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact)
    with pytest.raises(Forbidden):
        await actions.approve(db_session, other, draft.id, now())
    with pytest.raises(Forbidden):
        await page.build(db_session, other, rep.user_id, "UTC", now())
    assert (await page.build(db_session, admin, rep.user_id, "UTC", now())).rep.id == rep.user_id
    assert (await actions.approve(db_session, admin, draft.id, now())).status == "approved"


async def test_skipping_moves_on_and_discarding_keeps_the_step(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana", linkedin_status="connected")
    sequence = await sequence_with(db_session, rep, [email_step(), message_step(1)])
    await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact)

    await actions.discard(db_session, rep, draft.id, now())
    await db_session.refresh(draft)
    fresh = await draft_of(db_session, contact)
    assert draft.status == "discarded" and fresh.id != draft.id and fresh.run_id == draft.run_id and fresh.body is None and fresh.channel == "email"

    await actions.skip(db_session, rep, fresh.id, now())
    await db_session.refresh(fresh)
    run = await db_session.get(RunRecord, fresh.run_id)
    assert fresh.status == "skipped" and run.status == "skipped"
    assert (await draft_of(db_session, contact)).channel == "linkedin_message"


@pytest.mark.usefixtures("verify_off")
async def test_a_linkedin_step_sent_by_hand_is_logged_and_moves_on(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana", linkedin_status="none")
    sequence = await sequence_with(db_session, rep, [connect_step(), email_step(1)])
    await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact, body="Hi Dana", subject=None)
    with pytest.raises(Unprocessable, match="Approve it first"):
        await actions.mark_sent(db_session, rep, draft.id, now())
    await actions.approve(db_session, rep, draft.id, now())
    await actions.mark_sent(db_session, rep, draft.id, now())
    await db_session.refresh(draft)
    row = await db_session.get(ProspectRecord, contact, populate_existing=True)
    assert draft.status == "sent" and row.linkedin_status == "sent" and row.linkedin_last_at is not None
    activity = (await db_session.execute(text("SELECT type, content, metadata FROM activities WHERE contact_id = :id"), {"id": contact})).first()
    assert activity.type == "linkedin" and activity.content == "Hi Dana" and activity.metadata["event"] == "linkedin_connect"
    next_draft = await draft_of(db_session, contact)
    assert next_draft.channel == "email"
    context = await context_service.for_contact(db_session, contact, now())
    assert context["touches"][0]["channel"] == "linkedin" and context["drafts"][0]["final_body"] == "Hi Dana"
    with pytest.raises(Unprocessable, match="sent by hand"):
        await actions.mark_sent(db_session, rep, next_draft.id, now())


async def test_leaving_a_campaign_throws_away_whats_waiting(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    enrollment = await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact)
    await actions.approve(db_session, rep, draft.id, now())
    await engine.end(db_session, enrollment, "do_not_contact")
    await db_session.refresh(draft)
    assert draft.status == "discarded"


async def signal_on(session, *, contact: uuid.UUID | None = None, company: uuid.UUID | None = None, strength: str = "strong", at: datetime | None = None) -> IntentSignalRecord:
    signal = IntentSignalRecord(id=uuid.uuid4(), domain="acme.com", contact_id=contact, company_id=company, source="salesnav", polarity="positive", type="job_change", detail="New VP", strength=strength, is_trigger=True, created_at=at or now())
    session.add(signal)
    await session.flush()
    return signal


async def looked_at_signals(session) -> None:
    await outreach_settings.save_state(session, {"signals_seen_at": (now() - timedelta(hours=1)).isoformat()})


async def test_a_strong_signal_rewrites_the_draft_thats_waiting(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact)
    await looked_at_signals(db_session)
    await signal_on(db_session, contact=contact)
    assert await signals.scan(db_session, now() + timedelta(seconds=5)) == 1
    await db_session.refresh(draft)
    assert draft.needs_refresh is True and await open_tasks(db_session, "add_signal_touch") == []

    await set_slot(db_session)
    await drafter.plan(db_session, soon(), allowed=True)
    await db_session.refresh(draft)
    run = await db_session.get(StudioRunRecord, draft.drafting_run_id)
    await drafter.finish(db_session, run, status="succeeded", output={"drafts": [{"draft_id": str(draft.id), "subject": "Congrats", "body": "Saw the news"}]}, error=None, now=soon())
    await db_session.flush()
    await db_session.refresh(draft)
    assert "Saw the news" in draft.body and draft.updated_with_signal is True and draft.needs_refresh is False


async def test_with_nothing_waiting_a_signal_becomes_a_touch_outside_the_schedule(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, contact)
    first = await draft_of(db_session, contact)
    await actions.edit(db_session, rep, first.id, DraftEdit(subject="Mine", body="My own words"), now())
    await looked_at_signals(db_session)
    signal = await signal_on(db_session, company=company)
    await signal_on(db_session, company=company, strength="medium")
    assert await signals.scan(db_session, now() + timedelta(seconds=5)) == 1

    touch = await db_session.scalar(select(_d).where(_d.signal_id == signal.id))
    assert touch.step_index is None and touch.channel == "email" and touch.run_id is None
    assert len(await open_tasks(db_session, "add_signal_touch")) == 1

    await written_touch(db_session, touch)
    await actions.approve(db_session, rep, touch.id, now())
    assert await open_tasks(db_session, "add_signal_touch") == []
    # The schedule's untouched.
    assert (await db_session.get(_d, first.id)).status == "draft"
    await signals.scan(db_session, now() + timedelta(seconds=10))
    assert await db_session.scalar(select(_d).where(_d.signal_id == signal.id)) is not None


async def written_touch(session, touch: _d) -> None:
    touch.body, touch.generated_body, touch.subject = "Saw the news", "Saw the news", "Congrats"
    await session.flush()


async def test_the_first_look_at_signals_doesnt_set_off_old_news(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, contact)
    await outreach_settings.save_state(db_session, {"signals_seen_at": None})
    await signal_on(db_session, contact=contact, at=now() - timedelta(days=2))
    assert await signals.scan(db_session, now()) == 0
    assert await open_tasks(db_session, "add_signal_touch") == []


async def test_a_skipped_signal_touch_just_goes_away(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, contact)
    await looked_at_signals(db_session)
    signal = await signal_on(db_session, contact=contact)
    await signals.scan(db_session, now() + timedelta(seconds=5))
    touch = await db_session.scalar(select(_d).where(_d.signal_id == signal.id))
    await actions.skip(db_session, rep, touch.id, now())
    await db_session.refresh(touch)
    assert touch.status == "discarded" and await open_tasks(db_session, "add_signal_touch") == []


async def finished_campaign(session, rep: Actor) -> tuple[uuid.UUID, uuid.UUID]:
    company = await company_for(session, rep)
    contact = await person(session, rep, company, "Dana")
    sequence = await sequence_with(session, rep, [email_step()])
    await enrolled(session, rep, sequence, contact)
    await actions.skip(session, rep, (await draft_of(session, contact)).id, now())
    return contact, sequence


async def test_no_reply_after_the_last_step_asks_nurture_or_close(db_session):
    rep = await rep_actor(db_session)
    contact, sequence = await finished_campaign(db_session, rep)
    row = await db_session.get(ProspectRecord, contact, populate_existing=True)
    assert row.sequence_status == "no_response"
    finished = await campaign.finished_for(db_session, rep.user_id)
    assert finished[0].contact_name == "Dana Lee"

    await campaign.decide_finished(db_session, rep, finished[0].task_id, "nurture", now())
    back = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == contact, EnrollmentRecord.status == "queued"))
    assert back.sequence_id == sequence and (back.start_after - now()).days in (89, 90)
    assert await campaign.finished_for(db_session, rep.user_id) == []
    assert await campaign.release_queued(db_session, now()) == 0
    row.sequence_status = None
    await db_session.flush()
    assert await campaign.release_queued(db_session, now() + timedelta(days=91)) == 1


async def test_closing_a_finished_campaign_leaves_it_there(db_session):
    rep = await rep_actor(db_session)
    contact, _ = await finished_campaign(db_session, rep)
    finished = await campaign.finished_for(db_session, rep.user_id)
    await campaign.decide_finished(db_session, rep, finished[0].task_id, "close", now())
    assert await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == contact, EnrollmentRecord.status == "queued")) is None


async def test_the_page_sorts_what_a_rep_has_to_do(db_session):
    rep = await rep_actor(db_session)
    sequence = await sequence_with(db_session, rep, [email_step()])
    company = await company_for(db_session, rep)
    today, late, later, approved, gone = [await person(db_session, rep, company, name) for name in ("Today", "Late", "Later", "Approved", "Gone")]
    for contact in (today, late, later, approved, gone):
        await enrolled(db_session, rep, sequence, contact)
    moment = now()
    for contact, when in ((today, moment), (late, moment - timedelta(days=3)), (later, moment + timedelta(days=3)), (approved, moment)):
        draft = await written(db_session, contact)
        (await db_session.get(RunRecord, draft.run_id)).due_at = when
    await db_session.flush()
    await actions.approve(db_session, rep, (await draft_of(db_session, approved)).id, moment)
    gone_draft = await draft_of(db_session, gone)
    gone_draft.status, gone_draft.sent_at = "sent", moment
    await db_session.flush()

    found = await page.build(db_session, rep, None, "UTC", moment)
    names = lambda cards: [card.contact.name for card in cards]  # noqa: E731
    assert names(found.overdue) == ["Late Lee"] and names(found.upcoming) == ["Later Lee"] and names(found.approved) == ["Approved Lee"] and names(found.sent_today) == ["Gone Lee"]
    assert names(found.due_today) == ["Today Lee"] and found.replies == []
    card = found.due_today[0]
    assert card.step_index == 1 and card.step_total == 1 and card.goal == "Say hello" and card.account.name == "Acme" and card.contact.email_sendable is True and card.sequence_name == "Campaign"
    assert await page.count_for(db_session, rep, "UTC", moment) == 2


async def test_what_goes_into_a_draft_is_there_when_its_opened(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana", why_this_person="Runs services")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact)
    draft.inputs = {"signal_ids": ["s1"]}
    await signal_on(db_session, contact=contact, at=now() - timedelta(days=1))
    detail = await actions.open_draft(db_session, rep, draft.id, now())
    assert detail.card.contact.why_this_person == "Runs services" and detail.signals[0]["detail"] == "New VP" and detail.inputs == {"signal_ids": ["s1"]}


async def test_campaigns_run_in_the_outreach_window_not_the_workspaces(db_session):
    rep = await rep_actor(db_session)
    await _store(db_session, rep, {"outreach": {"window_start": "08:00", "window_end": "17:30"}, "window_start": "10:00", "window_end": "11:00"})
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana", timezone="America/New_York")
    sequence = await sequence_with(db_session, rep, [email_step(1)])
    await enrolled(db_session, rep, sequence, contact)
    run = await db_session.get(RunRecord, (await draft_of(db_session, contact)).run_id)
    conf = await engine.settings(db_session)
    window = engine.window_of(conf, await db_session.get(SequenceRecord, sequence), "America/New_York")
    assert window.start.hour == 8 and window.end.hour == 17 and window.end.minute == 30
    assert run.due_at is not None


def test_someone_with_no_time_zone_runs_on_their_company_or_region():
    contact = type("C", (), {"timezone": None, "phone": None})()
    account = lambda region, hq=None: type("A", (), {"region": region, "headquarters": hq, "name": "Acme"})()  # noqa: E731
    own = type("C", (), {"timezone": "Asia/Kolkata", "phone": None})()
    assert capacity.timezone_for(own, None) == "Asia/Kolkata"
    assert capacity.timezone_for(contact, account("United States")) in ("America/New_York", "America/Chicago", "America/Los_Angeles", "America/Denver")
    assert capacity.timezone_for(contact, None) is None


async def test_outreach_settings_say_whats_wrong(db_session):
    admin = await admin_actor(db_session)
    rep = await rep_actor(db_session, role="sdr")
    good = {"domains": ["try-acme.com"], "ps_line": "P.S.", "window_start": "08:00", "window_end": "17:30", "inbox_cap": 30, "ramp_week_1": 15, "ramp_week_2": 25, "bounce_pause_rate": 0.02, "late_stages": ["poc_wip"]}
    view = await outreach_settings.save(db_session, admin, OutreachSettingsChange(**good))
    assert view.domains == ["try-acme.com"] and view.ps_line == "P.S." and any(stage.id == "poc_wip" for stage in view.stages) and view.templates
    assert view.warmed_domains == ["beaconli.com", "beaconli.co"]  # the default, not sent, so not stored
    with pytest.raises(Forbidden):
        await outreach_settings.save(db_session, rep, OutreachSettingsChange(**good))
    for change, problem in (({"domains": ["beacon.li"]}, "beacon.li"), ({"domains": ["nope"]}, "isn't a domain"), ({"window_end": "07:00"}, "send window"), ({"ramp_week_1": 26}, "ramp"), ({"ramp_week_2": 31}, "ramp"), ({"default_sequence_id": uuid.uuid4()}, "live, reviewed"), ({"warmed_domains": ["beacon.li"]}, "beacon.li"), ({"warmed_domains": ["nope"]}, "isn't a domain")):
        with pytest.raises(Unprocessable, match=problem):
            await outreach_settings.save(db_session, admin, OutreachSettingsChange(**{**good, **change}))


async def test_a_save_stores_only_what_was_sent_and_never_pins_a_default(db_session):
    """Verify's save of the inboxes card (5 Nov) sent the whole form: a cap nobody edited must never be written."""
    admin = await admin_actor(db_session)

    async def stored() -> dict:
        row = await db_session.get(SettingsRecord, 1, populate_existing=True)
        return dict(((row.settings or {}) if row is not None else {}).get("outreach") or {})

    def changed(before: dict, after: dict) -> set[str]:
        return {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}

    await outreach_settings.view(db_session, admin)  # the first look seeds the default template, and only that
    assert set(await stored()) <= {"default_sequence_id"}
    before = await stored()
    view = await outreach_settings.save(db_session, admin, OutreachSettingsChange(domains=["beaconli.com", "beaconli.mx"]))
    assert view.domains == ["beaconli.com", "beaconli.mx"]
    assert changed(before, await stored()) == {"domains"}  # caps, ramp, window and the rest aren't written or pinned
    before = await stored()
    await outreach_settings.save(db_session, admin, OutreachSettingsChange(ps_line="P.S. no thanks"))
    assert changed(before, await stored()) == {"ps_line"}
    # The whole result still has to make sense: a ramp past the cap it climbs to is refused, defaults included.
    with pytest.raises(Unprocessable, match="ramp"):
        await outreach_settings.save(db_session, admin, OutreachSettingsChange(ramp_week_2=view.inbox_cap + 1))
    assert changed(before, await stored()) == {"ps_line"}  # refused, so nothing written


def test_the_new_template_says_what_each_step_is_for():
    steps = templates.TEMPLATES[templates.BEACON_19_DAY]["steps"]
    assert all(step.get("goal") for step in steps if step["kind"] != "call")


async def test_the_api_opens_to_the_rep_and_answers_in_their_own_words(api, db_session):
    user = await make_user(db_session, role="ae", name="Ada Rep", email=f"ada.{uuid.uuid4().hex[:6]}@beacon.li")
    rep = Actor(user_id=user, email="ada@beacon.li", name="Ada Rep", role="ae")
    await make_inbox(db_session, rep, f"ada.{uuid.uuid4().hex[:6]}@trybeacon.co")
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [email_step()])
    await enrolled(db_session, rep, sequence, contact)
    draft = await written(db_session, contact)
    await db_session.commit()
    headers = bearer(token_for(user, "ae"))

    review = (await api.get("/api/v2/outreach/review", params={"tz": "UTC"}, headers=headers)).json()
    assert review["rep"]["id"] == str(user) and len(review["due_today"] + review["upcoming"] + review["overdue"]) == 1
    assert (await api.get("/api/v2/outreach/review/count", params={"tz": "UTC"}, headers=headers)).status_code == 200
    assert (await api.post(f"/api/v2/outreach/drafts/{draft.id}/open", headers=headers)).json()["card"]["opened"] is True
    assert (await api.patch(f"/api/v2/outreach/drafts/{draft.id}", json={"subject": "Hi", "body": "Mine"}, headers=headers)).json()["edited"] is True
    assert (await api.post(f"/api/v2/outreach/drafts/{draft.id}/approve", headers=headers)).json()["status"] == "approved"
    assert (await api.post("/api/v2/outreach/drafts/approve", json={"ids": [str(draft.id)]}, headers=headers)).json()["approved"] == 0
    assert (await api.post(f"/api/v2/outreach/drafts/{draft.id}/unapprove", headers=headers)).json()["status"] == "draft"
    assert (await api.get("/api/v2/outreach/settings", headers=headers)).json()["can_edit"] is False
