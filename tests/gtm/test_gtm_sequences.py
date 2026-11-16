"""Sequences, rebuilt (2026-10-28): versions, enrolling, the engine's timing and checks, and what stops someone."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select, text, update

from app.services.sequences import complete_cadence_step, skip_cadence_step
from gtm.modules.sequences import actions as sequence_actions, engine, enroll as enroll_module, inbound, manage, rules, sending, service
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import add_activity, bearer, insert_row, link_stakeholder, make_account, make_deal, make_prospect, make_user, token_for

ALL_DAY = {"window_start": "00:00", "window_end": "23:59", "days": [0, 1, 2, 3, 4, 5, 6]}
CALL = {"kind": "call", "wait_amount": 0, "wait_unit": "business_days", "title": "Call {{first_name}}", "notes": "Mention the email."}
EMAIL = {"kind": "email", "wait_amount": 0, "wait_unit": "business_days", "email_mode": "auto", "subject": "Hi {{first_name}}",
         "body": "Hello {{first_name}} at {{company}}.\n\n{{sender_first_name}}"}  # fmt: skip
FOLLOW_UP = {**EMAIL, "subject": None, "body": "Following up, {{first_name}}.", "wait_amount": 1, "wait_unit": "hours"}


@pytest.fixture(autouse=True)
def automatic_sequences(monkeypatch):
    """These are about the engine people already in an automatic sequence still run on. New sequences are reviewed; see test_gtm_outreach."""

    async def open_to_everyone(session, sequence):
        return False

    monkeypatch.setattr(service, "NEW_ARE_REVIEWED", False)
    monkeypatch.setattr(manage, "NEW_ARE_REVIEWED", False)
    monkeypatch.setattr(enroll_module, "closed_to_new_people", open_to_everyone)




async def live(api, headers, steps, *, name="Outbound", settings=None) -> str:
    """A published, live sequence with these steps (sending all day so tests don't depend on the clock)."""
    created = (await api.post("/api/v2/sequences", json={"name": name}, headers=headers)).json()
    await api.put(f"/api/v2/sequences/{created['id']}/draft", json={"steps": steps}, headers=headers)
    await api.patch(f"/api/v2/sequences/{created['id']}", json={"settings": settings or ALL_DAY}, headers=headers)
    published = await api.post(f"/api/v2/sequences/{created['id']}/publish", json={}, headers=headers)
    assert published.status_code == 200, published.text
    return created["id"]


async def runs_of(db_session, prospect_id) -> list[RunRecord]:
    enrollment = (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == prospect_id))).first()
    return list((await db_session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id).order_by(RunRecord.step_number))).all())


# A Tuesday afternoon: inside any sending hours and clear of a day's end, so the daily cap and the window don't depend on when the suite runs.
PINNED = datetime(2026, 11, 3, 15, 0)


@pytest.fixture
def pinned_clock(monkeypatch):
    monkeypatch.setattr(engine, "now_utc", lambda: PINNED)


async def due_now(db_session) -> None:
    await db_session.execute(update(RunRecord).where(RunRecord.status.in_(("scheduled", "queued"))).values(due_at=engine.now_utc() - timedelta(minutes=1)))


async def test_a_template_becomes_a_draft_and_publishing_makes_it_live(api, db_session):
    rep = bearer(token_for(await make_user(db_session, role="sdr"), "sdr"))
    templates = (await api.get("/api/v2/sequences/templates", headers=rep)).json()
    assert {t["key"] for t in templates} >= {"blank", "enterprise_outbound", "inbound_follow_up"}
    created = (await api.post("/api/v2/sequences", json={"name": "Q1 outbound", "template": "enterprise_outbound"}, headers=rep)).json()
    assert created["status"] == "draft" and len(created["draft_steps"]) == 7
    assert created["draft_steps"][0]["summary"].startswith("Right away, then LinkedIn")
    assert "only if they have a phone number" in created["draft_steps"][2]["summary"]
    published = (await api.post(f"/api/v2/sequences/{created['id']}/publish", json={"note": "First cut"}, headers=rep)).json()
    assert published["status"] == "live" or published["status"] == "active"
    assert published["version"] == 1 and published["draft_steps"] is None and len(published["steps"]) == 7


async def test_a_version_with_problems_does_not_publish(api, db_session):
    rep = bearer(token_for(await make_user(db_session, role="sdr"), "sdr"))
    created = (await api.post("/api/v2/sequences", json={"name": "Broken"}, headers=rep)).json()
    saved = (await api.put(f"/api/v2/sequences/{created['id']}/draft", json={"steps": [{**EMAIL, "subject": None, "body": "Hi {{nickname}}"}]},
                           headers=rep)).json()  # fmt: skip
    assert saved["draft_steps"][0]["problems"] == ["The first email needs a subject.", "Unknown field: {{nickname}}."]
    refused = await api.post(f"/api/v2/sequences/{created['id']}/publish", json={}, headers=rep)
    assert refused.status_code == 422 and "subject" in refused.json()["detail"]


async def test_only_its_owner_or_an_admin_changes_a_sequence(api, db_session):
    owner = bearer(token_for(await make_user(db_session, role="sdr"), "sdr"))
    other = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    sequence_id = await live(api, owner, [CALL])
    assert (await api.get(f"/api/v2/sequences/{sequence_id}", headers=other)).json()["can_edit"] is False
    assert (await api.put(f"/api/v2/sequences/{sequence_id}/draft", json={"steps": [CALL]}, headers=other)).status_code == 403


async def test_adding_everyone_at_an_account_leaves_out_people_on_its_open_deal(api, db_session):
    rep_id = await make_user(db_session, role="ae")
    rep = bearer(token_for(rep_id, "ae"))
    sequence_id = await live(api, rep, [EMAIL])
    account = await make_account(db_session, name="Dealing", assigned_to_id=rep_id)
    deal = await make_deal(db_session, account, name="Dealing - Beacon", assigned_to_id=rep_id)
    on_deal = await make_prospect(db_session, account, assigned_to_id=rep_id)
    await link_stakeholder(db_session, deal, on_deal)
    other = await make_prospect(db_session, account, assigned_to_id=rep_id, first_name="Other")
    ids = [str(on_deal), str(other)]

    # Picking the person by hand is the rep's call: only "everyone" leaves them out.
    picked = (await api.post(f"/api/v2/sequences/{sequence_id}/enroll/check", json={"prospect_ids": ids}, headers=rep)).json()
    everyone = (await api.post(f"/api/v2/sequences/{sequence_id}/enroll/check", json={"prospect_ids": ids, "everyone": True}, headers=rep)).json()
    result = (await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": ids, "everyone": True}, headers=rep)).json()

    assert [check["ok"] for check in picked] == [True, True]
    assert everyone[0]["reason"] == "On an open deal (Dealing - Beacon)." and everyone[1]["ok"] is True
    assert result["enrolled"] == 1 and result["skipped"][0]["prospect_id"] == str(on_deal)


async def test_a_rep_can_pick_a_customer_but_nothing_automatic_does(api, db_session):
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [EMAIL])
    account = await make_account(db_session, name="Bought", sdr_id=rep_id)
    await make_deal(db_session, account, stage="closed_won")
    person = await make_prospect(db_session, account, sdr_id=rep_id)

    by_hand = (await api.post(f"/api/v2/sequences/{sequence_id}/enroll/check", json={"prospect_ids": [str(person)]}, headers=rep)).json()
    automatic = await rules.checks(db_session, actor_id=rep_id, is_admin=False, prospect_ids=[person], emails=False, settings={}, reviewed=True, automatic=True)

    assert by_hand[0]["ok"] is True and by_hand[0]["note"] == "Their account is a customer."
    assert automatic[0].ok is False and automatic[0].reason == "Their account is a customer."


async def test_enroll_checks_say_why_someone_cant_join(api, db_session):
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    ae_id = await make_user(db_session, role="ae", name="Avery")
    sequence_id = await live(api, rep, [EMAIL])
    account = await make_account(db_session, name="Ours", sdr_id=rep_id)
    fine = await make_prospect(db_session, account, sdr_id=rep_id)
    dnc = await make_prospect(db_session, account, sdr_id=rep_id, account_status="dnd")
    no_email = await make_prospect(db_session, account, sdr_id=rep_id, email=None)
    not_mine = await make_prospect(db_session, await make_account(db_session, name="Theirs"))
    with_deal = await make_account(db_session, name="Dealing", sdr_id=rep_id)
    await make_deal(db_session, with_deal, name="Dealing - Beacon", assigned_to_id=ae_id)
    on_deal = await make_prospect(db_session, with_deal, sdr_id=rep_id)
    ids = [str(p) for p in (fine, dnc, no_email, not_mine, on_deal)]
    checks = {c["prospect_id"]: c for c in (await api.post(f"/api/v2/sequences/{sequence_id}/enroll/check", json={"prospect_ids": ids}, headers=rep)).json()}
    assert checks[str(fine)]["ok"] is True
    assert checks[str(dnc)]["reason"] == "Marked do not contact."
    assert checks[str(no_email)]["reason"] == "No email address, and this sequence sends email."
    assert checks[str(not_mine)]["reason"].startswith("Only their AE or SDR")
    assert checks[str(on_deal)]["reason"] == "Their account has an open deal (Dealing - Beacon)."
    result = (await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": ids}, headers=rep)).json()
    assert result["enrolled"] == 1 and len(result["skipped"]) == 4
    again = (await api.post(f"/api/v2/sequences/{sequence_id}/enroll/check", json={"prospect_ids": [str(fine)]}, headers=rep)).json()
    assert again[0]["reason"] == "Already in your campaign “Outbound”."


async def test_a_call_becomes_a_task_and_logging_it_moves_on_to_the_email(api, db_session):
    rep_id = await make_user(db_session, role="sdr", name="Jacob Rao")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [CALL, EMAIL])
    prospect = await make_prospect(db_session, await make_account(db_session, name="Acme"), first_name="Ada", sdr_id=rep_id, phone="+1 415 555 0100")
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    call, = await runs_of(db_session, prospect)
    assert call.status == "waiting" and call.task_id is not None
    title = await db_session.scalar(text("SELECT title FROM tasks WHERE id = :id"), {"id": call.task_id})
    assert title == "Call Ada"
    assert await complete_cadence_step(db_session, task_id=call.task_id, contact_id=prospect) is True
    assert await complete_cadence_step(db_session, task_id=call.task_id, contact_id=prospect) is False  # a double save moves once
    call, email = await runs_of(db_session, prospect)
    assert call.status == "done" and email.status == "scheduled" and email.kind == "email"


async def test_a_steps_own_template_is_tidied_as_it_goes_but_a_reps_words_come_back_to_them(api, db_session, pinned_clock):
    block = "We spoke about how the team runs implementations and where the delay sits, since most of it comes from configuration work that repeats on every project. Beacon takes that repeatable work off the consultants so they can spend their time with the customer instead. Teams usually see the difference in the first few projects they run this way. Would it be worth a short call next week?"
    rep_id = await make_user(db_session, role="sdr", name="Jacob Rao")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [{**EMAIL, "body": block}])
    ada = await make_prospect(db_session, await make_account(db_session, name="Acme"), first_name="Ada", sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(ada)]}, headers=rep)
    await due_now(db_session)
    job, = await sending.claim_due(db_session)
    assert job.body.startswith("Hi Ada,\n\nWe spoke about") and job.body.endswith("Best,\nJacob") and "\n\nWould it be worth a short call next week?\n\n" in job.body

    bea = await make_prospect(db_session, await make_account(db_session, name="Globex"), first_name="Bea", sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(bea)]}, headers=rep)
    await due_now(db_session)
    run, = await runs_of(db_session, bea)
    run.subject, run.body = "Hello", block
    await db_session.flush()
    actor = Actor(user_id=rep_id, email="jacob@beacon.li", name="Jacob Rao", role="sdr")
    with pytest.raises(Unprocessable, match="one long block"):
        await sequence_actions.send(db_session, actor, run.id)
    assert await sending.claim_due(db_session) == []
    assert run.status == "attention" and "one long block" in run.attention and run.body == block


async def test_emails_are_claimed_once_filled_in_and_follow_ups_reply_in_the_thread(api, db_session, pinned_clock):
    rep_id = await make_user(db_session, role="sdr", name="Jacob Rao")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [EMAIL, FOLLOW_UP])
    prospect = await make_prospect(db_session, await make_account(db_session, name="Acme"), first_name="Ada", sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    await due_now(db_session)
    job, = await sending.claim_due(db_session)
    assert job.subject == "Hi Ada" and job.body.startswith("Hello Ada at Acme.") and job.body.endswith("Jacob")
    assert await sending.claim_due(db_session) == []  # already sending
    await sending.record_sent(db_session, job.run_id, message_id="<m1@mail>", gmail_thread_id="t1", sender_email="jacob@beacon.li", activity_id=None)
    await due_now(db_session)
    await db_session.execute(update(RunRecord).where(RunRecord.status == "sent").values(done_at=engine.now_utc() - timedelta(hours=2)))
    follow, = await sending.claim_due(db_session)
    assert follow.subject == "Re: Hi Ada" and follow.in_reply_to == "<m1@mail>" and follow.gmail_thread_id == "t1"


async def test_a_blank_merge_field_waits_for_the_rep_instead_of_sending(api, db_session, pinned_clock):
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [{**EMAIL, "body": "Hi {{first_name}}, as {{title}} you..."}])
    prospect = await make_prospect(db_session, await make_account(db_session), first_name="Ada", sdr_id=rep_id, title=None)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    await due_now(db_session)
    assert await sending.claim_due(db_session) == []
    run, = await runs_of(db_session, prospect)
    assert run.status == "attention" and run.attention == "Fill in Title, or edit the email." and run.task_id is not None
    fixed = (await api.put(f"/api/v2/sequences/runs/{run.id}", json={"subject": "Hi Ada", "body": "Hi Ada, quick one."}, headers=rep)).json()
    assert fixed["runs"][0]["status"] in ("waiting", "scheduled")


async def test_the_daily_cap_holds_the_rest_for_another_day(api, db_session, pinned_clock):
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    await db_session.execute(text("INSERT INTO sequence_settings (id, settings) VALUES (1, '{\"daily_cap\": 1, \"min_gap_minutes\": 1, \"max_gap_minutes\": 1}') "
                                  "ON CONFLICT (id) DO UPDATE SET settings = EXCLUDED.settings"))  # fmt: skip
    sequence_id = await live(api, rep, [EMAIL])
    account = await make_account(db_session)
    people = [await make_prospect(db_session, account, sdr_id=rep_id) for _ in range(2)]
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(p) for p in people]}, headers=rep)
    await due_now(db_session)
    job, = await sending.claim_due(db_session)
    await sending.record_sent(db_session, job.run_id, message_id="<a@mail>", gmail_thread_id="ta", sender_email="x@beacon.li", activity_id=None)
    await due_now(db_session)
    assert await sending.claim_due(db_session) == []
    held = (await db_session.scalars(select(RunRecord).where(RunRecord.status == "scheduled"))).all()
    assert len(held) == 1 and held[0].due_at > PINNED


async def test_a_reply_stops_the_sequence_and_pauses_the_rest_of_the_account(api, db_session):
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [CALL, EMAIL])
    account = await make_account(db_session)
    first, second = [await make_prospect(db_session, account, sdr_id=rep_id) for _ in range(2)]
    body = {"prospect_ids": [str(first), str(second)], "as_account": True, "stagger_days": 1}
    assert (await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json=body, headers=rep)).json()["enrolled"] == 2
    await inbound.on_reply(db_session, first)
    enrollments = {e.contact_id: e for e in (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.sequence_id == uuid.UUID(sequence_id)))).all()}
    assert enrollments[first].status == "stopped" and enrollments[first].stop_reason == "replied"
    assert enrollments[second].status == "paused" and enrollments[second].pause_reason == "Someone at their company replied"
    open_tasks = await db_session.scalar(text("SELECT count(*) FROM tasks WHERE enrollment_id = :e AND status = 'open'"), {"e": enrollments[first].id})
    assert open_tasks == 0


async def test_an_out_of_office_pauses_until_they_are_back(api, db_session):
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [CALL])
    prospect = await make_prospect(db_session, await make_account(db_session), sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    back = date.today() + timedelta(days=5)
    assert await inbound.on_auto_reply(db_session, prospect, back=back) == 1
    enrollment = (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == prospect))).one()
    assert enrollment.status == "paused" and enrollment.paused_until.date() == back + timedelta(days=1)
    enrollment.paused_until = datetime.utcnow() - timedelta(minutes=1)
    assert await engine.resume_due(db_session) == 1
    run, = await runs_of(db_session, prospect)
    assert enrollment.status == "active" and run.task_id is not None


async def test_a_bounce_stops_the_sequence_and_marks_the_address(api, db_session, pinned_clock):
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [EMAIL, FOLLOW_UP])
    prospect = await make_prospect(db_session, await make_account(db_session), sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    await due_now(db_session)
    job, = await sending.claim_due(db_session)
    await sending.record_sent(db_session, job.run_id, message_id="<gone@mail>", gmail_thread_id="tg", sender_email="x@beacon.li", activity_id=None)
    assert await inbound.on_bounce(db_session, message_ids=["<gone@mail>"], addresses=[]) == 1
    sent, follow = await runs_of(db_session, prospect)
    status = await db_session.scalar(text("SELECT sequence_status FROM contacts WHERE id = :id"), {"id": prospect})
    assert sent.status == "bounced" and follow.status == "cancelled" and status == "bounced"


async def test_dismissing_a_step_task_skips_just_that_step(api, db_session):
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [CALL, {**CALL, "title": "Call again"}])
    prospect = await make_prospect(db_session, await make_account(db_session), sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    first, = await runs_of(db_session, prospect)
    await skip_cadence_step(db_session, task_id=first.task_id)
    first, second = await runs_of(db_session, prospect)
    assert first.status == "skipped" and second.status == "waiting"


async def test_a_step_with_an_only_if_that_doesnt_hold_is_skipped(api, db_session):
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [{**CALL, "condition": "has_phone"}, {**CALL, "title": "LinkedIn instead"}])
    prospect = await make_prospect(db_session, await make_account(db_session), sdr_id=rep_id, phone=None)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    skipped, next_one = await runs_of(db_session, prospect)
    assert skipped.status == "skipped" and skipped.outcome == "condition" and next_one.status == "waiting"


async def test_people_on_a_version_stay_on_it_when_a_new_one_is_published(api, db_session):
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [CALL])
    account = await make_account(db_session)
    early = await make_prospect(db_session, account, sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(early)]}, headers=rep)
    draft = (await api.post(f"/api/v2/sequences/{sequence_id}/draft", headers=rep)).json()
    assert len(draft["draft_steps"]) == 1
    await api.put(f"/api/v2/sequences/{sequence_id}/draft", json={"steps": [CALL, EMAIL]}, headers=rep)
    published = (await api.post(f"/api/v2/sequences/{sequence_id}/publish", json={"note": "Added an email"}, headers=rep)).json()
    assert published["version"] == 2 and [v["number"] for v in published["versions"]] == [2, 1]
    late = await make_prospect(db_session, account, sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(late)]}, headers=rep)
    sequence = await db_session.get(SequenceRecord, uuid.UUID(sequence_id))
    versions = {e.contact_id: e.version_id for e in (await db_session.scalars(select(EnrollmentRecord))).all()}
    assert versions[late] == sequence.current_version_id and versions[early] != sequence.current_version_id


async def test_the_prospect_view_people_results_and_preview(api, db_session):
    rep_id = await make_user(db_session, role="sdr", name="Jacob Rao")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [CALL, EMAIL])
    prospect = await make_prospect(db_session, await make_account(db_session, name="Acme"), first_name="Ada", sdr_id=rep_id, timezone="Asia/Kolkata")
    preview = (await api.post(f"/api/v2/sequences/{sequence_id}/preview", json={"prospect_id": str(prospect)}, headers=rep)).json()
    assert preview["timezone"] == "Asia/Kolkata" and preview["items"][0]["subject"] == "Call Ada" and preview["items"][1]["subject"] == "Hi Ada"
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    view = (await api.get(f"/api/v2/sequences/prospects/{prospect}", headers=rep)).json()
    assert view["current"]["status"] == "active" and [r["status"] for r in view["current"]["runs"]] == ["waiting", "planned"]
    assert view["can_enroll"] is False
    assert view["engagement"]["emails_sent"] == 0 and view["engagement"]["automatic_emails"] == 0 and view["manual_email"] is None
    people = (await api.get(f"/api/v2/sequences/{sequence_id}/people", headers=rep)).json()
    assert people["counts"]["active"] == 1 and people["items"][0]["account"] == "Acme"
    paused = (await api.post(f"/api/v2/sequences/enrollments/{view['current']['id']}/pause", headers=rep)).json()
    assert paused["status"] == "paused"
    removed = (await api.post(f"/api/v2/sequences/enrollments/{view['current']['id']}/remove", headers=rep)).json()
    assert removed["status"] == "removed" and removed["stop_label"] == "Taken out"
    results = (await api.get(f"/api/v2/sequences/{sequence_id}/results", headers=rep)).json()
    assert results["enrolled"] == 1 and results["people"]["removed"] == 1


async def test_an_admin_adding_someone_elses_prospects_sends_from_their_rep_unless_they_pick_their_own(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    admin_id = await make_user(db_session, role="admin")
    admin = bearer(token_for(admin_id, "admin"))
    sequence_id = await live(api, admin, [CALL])
    first, second = [await make_prospect(db_session, None, first_name=name, sdr_id=sdr) for name in ("Ana", "Bo")]
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(first)]}, headers=admin)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(second)], "send_as": "me"}, headers=admin)
    senders = dict((await db_session.execute(select(EnrollmentRecord.contact_id, EnrollmentRecord.sender_id)
                                             .where(EnrollmentRecord.contact_id.in_([first, second])))).all())  # fmt: skip
    assert senders == {first: sdr, second: admin_id}


def test_bounces_and_out_of_office_replies_are_recognised():
    assert inbound.is_bounce("mailer-daemon@googlemail.com", "Delivery Status Notification (Failure)")
    assert not inbound.is_bounce("ada@acme.com", "Re: undeliverable invoice")
    assert inbound.is_auto_reply("Automatic reply: Quick question", None) and inbound.is_auto_reply("Re: hi", "auto_reply")
    today = date(2026, 10, 28)
    assert inbound.return_date("I'm out until Monday, 2nd November", today) == date(2026, 11, 2)
    assert inbound.return_date("Back on November 4th.", today) == date(2026, 11, 4)
    assert inbound.return_date("Returning 2026-11-09", today) == date(2026, 11, 9)
    assert inbound.return_date("Out of office.", today) is None
    assert inbound.bounced_addresses("Final-Recipient: rfc822; gone@acme.com\nStatus: 5.1.1") == ["gone@acme.com"]


async def test_a_new_owner_takes_over_the_sequence_and_its_tasks(api, db_session):
    from app.services.sequences import follow_owner_change

    old_id, new_id = await make_user(db_session, role="sdr"), await make_user(db_session, role="sdr")
    rep = bearer(token_for(old_id, "sdr"))
    sequence_id = await live(api, rep, [CALL])
    prospect = await make_prospect(db_session, await make_account(db_session), sdr_id=old_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    assert await follow_owner_change(db_session, contact_id=prospect, previous_owner_id=old_id, new_owner_id=new_id) == 1
    run, = await runs_of(db_session, prospect)
    enrollment = (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == prospect))).one()
    holder = await db_session.scalar(text("SELECT assigned_to_id FROM tasks WHERE id = :id"), {"id": run.task_id})
    assert enrollment.sender_id == new_id and holder == new_id


async def test_a_step_skipped_while_paused_carries_on_after_resume(api, db_session):
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [CALL, {**CALL, "title": "Call again"}])
    prospect = await make_prospect(db_session, await make_account(db_session), sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    first, = await runs_of(db_session, prospect)
    enrollment = (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == prospect))).one()
    assert (await api.post(f"/api/v2/sequences/enrollments/{enrollment.id}/pause", headers=rep)).status_code == 200
    assert (await api.post(f"/api/v2/sequences/runs/{first.id}/skip", headers=rep)).status_code == 200
    resumed = (await api.post(f"/api/v2/sequences/enrollments/{enrollment.id}/resume", headers=rep)).json()
    assert resumed["status"] == "active"
    first, second = await runs_of(db_session, prospect)
    assert first.status == "skipped" and second.status == "waiting" and second.task_id is not None


async def test_an_email_sent_just_as_they_paused_still_leads_to_the_next_step_on_resume(api, db_session, pinned_clock):
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [EMAIL, CALL])
    prospect = await make_prospect(db_session, await make_account(db_session), sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    await due_now(db_session)
    job, = await sending.claim_due(db_session)
    enrollment = (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == prospect))).one()
    await api.post(f"/api/v2/sequences/enrollments/{enrollment.id}/pause", headers=rep)
    await sending.record_sent(db_session, job.run_id, message_id="<p1@mail>", gmail_thread_id="tp", sender_email="x@beacon.li", activity_id=None)
    await engine.resume(db_session, enrollment, await engine.settings(db_session))
    sent, call = await runs_of(db_session, prospect)
    assert sent.status == "sent" and call.status == "waiting" and call.task_id is not None


async def test_a_zippy_draft_waits_for_the_rep_even_on_a_step_that_sends_on_its_own(api, db_session, gtm_app, pinned_clock):
    from types import SimpleNamespace

    from gtm.platform import ai

    class Messages:
        async def create(self, **_kwargs):
            text_block = SimpleNamespace(type="text", text='{"subject": "Onboarding at Acme", "body": "Hi Ada, a quick one about onboarding."}')
            return SimpleNamespace(content=[text_block], usage=SimpleNamespace(input_tokens=120, output_tokens=40))

    gtm_app.dependency_overrides[ai.claude_client] = lambda: SimpleNamespace(messages=Messages())
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    zippy = {**EMAIL, "body": None, "ai_instructions": "Ask about their onboarding."}
    sequence_id = await live(api, rep, [zippy])
    prospect = await make_prospect(db_session, await make_account(db_session, name="Acme"), first_name="Ada", sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    run, = await runs_of(db_session, prospect)
    assert run.status == "scheduled"
    drafted = await api.post("/api/v2/sequences/drafts", json={"run_ids": [str(run.id)]}, headers=rep)
    assert drafted.status_code == 200, drafted.text
    await due_now(db_session)
    assert await sending.claim_due(db_session) == []  # Zippy's words never go out before someone reads them
    run, = await runs_of(db_session, prospect)
    assert run.status == "waiting" and run.task_id is not None and run.body.startswith("Hi Ada")
    sent = (await api.post(f"/api/v2/sequences/runs/{run.id}/send", headers=rep)).json()
    assert sent["runs"][0]["status"] == "queued"


async def test_a_zippy_draft_follows_the_teams_prompts(api, db_session, gtm_app):
    from types import SimpleNamespace

    from gtm.platform import ai

    asked = []

    class Messages:
        async def create(self, **kwargs):
            asked.append(kwargs["messages"][0]["content"])
            text_block = SimpleNamespace(type="text", text='{"subject": "Onboarding", "body": "Is onboarding slow at Acme?"}')
            return SimpleNamespace(content=[text_block], usage=SimpleNamespace(input_tokens=120, output_tokens=40))

    gtm_app.dependency_overrides[ai.claude_client] = lambda: SimpleNamespace(messages=Messages())
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    assert (await api.put("/api/v2/prompts/voice", json={"instructions": "Sound like a neighbour"}, headers=admin)).status_code == 200
    assert (await api.put("/api/v2/prompts/email_new", json={"instructions": "Open with a question", "samples": ["Is onboarding slow?"]}, headers=admin)).status_code == 200
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [{**EMAIL, "body": None, "ai_instructions": "Ask about their onboarding."}])
    prospect = await make_prospect(db_session, await make_account(db_session, name="Acme"), first_name="Ada", sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    run, = await runs_of(db_session, prospect)
    assert (await api.post("/api/v2/sequences/drafts", json={"run_ids": [str(run.id)]}, headers=rep)).status_code == 200
    assert "Sound like a neighbour" in asked[0] and "Open with a question" in asked[0] and "Is onboarding slow?" in asked[0] and "Ask about their onboarding." in asked[0]


async def test_spacing_the_starts_applies_without_treating_them_as_one_account(api, db_session):
    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [CALL])
    account = await make_account(db_session)
    people = [await make_prospect(db_session, account, sdr_id=rep_id) for _ in range(2)]
    body = {"prospect_ids": [str(p) for p in people], "stagger_days": 2, "as_account": False}
    assert (await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json=body, headers=rep)).json()["enrolled"] == 2
    first, = await runs_of(db_session, people[0])
    second, = await runs_of(db_session, people[1])
    assert second.due_at - first.due_at > timedelta(days=1, hours=20)
    groups = {e.group_id for e in (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.contact_id.in_(people)))).all()}
    assert groups == {None}  # not one account: a reply from one doesn't pause the other


async def test_an_email_gmail_took_is_never_sent_again_when_recording_it_fails(api, db_session, monkeypatch, pinned_clock):
    from contextlib import asynccontextmanager

    from app.clients import gmail_sender
    from app.tasks import sequence_runner

    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    now = datetime.utcnow()
    await insert_row(db_session, "user_email_connections", user_id=rep_id, email_address="rep@beacon.test", token_data=json.dumps({"token": "t"}),
                     is_active=True, backfill_completed=False, backfill_days=90, is_admin_folder=False, connected_at=now, updated_at=now)  # fmt: skip
    sequence_id = await live(api, rep, [EMAIL, FOLLOW_UP])
    prospect = await make_prospect(db_session, await make_account(db_session, name="Acme"), first_name="Ada", sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    await due_now(db_session)
    job, = await sending.claim_due(db_session)
    await db_session.commit()

    sends = []

    async def gmail(**kwargs):
        sends.append(kwargs["to"])
        return {"status": "sent", "message_id": "<once@mail>", "thread_id": "t-once"}, kwargs["token_data"]

    record_sent, calls = sending.record_sent, []

    async def blinks_once(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("the database blinked")
        return await record_sent(*args, **kwargs)

    monkeypatch.setattr(gmail_sender, "send_gmail_email", gmail)
    monkeypatch.setattr(sending, "record_sent", blinks_once)
    monkeypatch.setattr(get_settings(), "outreach_nonprod_recipients", job.to)

    @asynccontextmanager
    async def same_session():
        yield db_session

    assert await sequence_runner._deliver(same_session, job) is False
    sent, follow = await runs_of(db_session, prospect)
    assert sends == [job.to]
    assert sent.status == "sent" and sent.message_id == "<once@mail>"  # not "scheduled" for a retry that emails them again
    assert follow.status == "scheduled"


async def test_outside_production_a_sequence_email_only_reaches_whos_listed(api, db_session, monkeypatch, pinned_clock):
    """Staging runs on a copy of production's contacts, and this is what stops it emailing them."""
    from contextlib import asynccontextmanager

    from app.clients import gmail_sender
    from app.clients.instantly import InstantlyClient
    from app.tasks import sequence_runner

    rep_id = await make_user(db_session, role="sdr")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [EMAIL])
    prospect = await make_prospect(db_session, await make_account(db_session, name="Acme"), first_name="Ada", sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=rep)
    await due_now(db_session)
    job, = await sending.claim_due(db_session)
    called = []

    async def gmail(**kwargs):
        called.append(kwargs)
        return {"status": "sent"}, kwargs["token_data"]

    async def handed(self, **kwargs):
        called.append(kwargs)

    monkeypatch.setattr(gmail_sender, "send_gmail_email", gmail)
    monkeypatch.setattr(InstantlyClient, "add_lead", handed)
    monkeypatch.setattr(get_settings(), "outreach_nonprod_recipients", "")

    @asynccontextmanager
    async def same_session():
        yield db_session

    assert await sequence_runner._deliver(same_session, job) is True
    assert called == []
    run, = await runs_of(db_session, prospect)
    assert run.status == "attention" and "OUTREACH_NONPROD_RECIPIENTS" in run.attention


async def test_an_admin_sending_as_the_sdr_isnt_stopped_by_that_sdrs_own_recent_calls(api, db_session):
    sdr = await make_user(db_session, role="sdr", name="Mahesh Rao")
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    sequence_id = await live(api, admin, [CALL])
    prospect = await make_prospect(db_session, await make_account(db_session, sdr_id=sdr), sdr_id=sdr)
    await add_activity(db_session, contact_id=prospect, type="call", call_outcome="connected", created_by_id=sdr, created_at=datetime.utcnow() - timedelta(days=3))

    async def check(**body) -> dict:
        return (await api.post(f"/api/v2/sequences/{sequence_id}/enroll/check", json={"prospect_ids": [str(prospect)], **body}, headers=admin)).json()[0]

    assert (await check())["ok"] is True  # it sends from Mahesh, who made the call
    assert (await check(send_as="owner"))["ok"] is True
    mine = await check(send_as="me")  # from the admin's own mailbox, Mahesh's call is a teammate's
    assert mine["ok"] is False and mine["reason"].startswith("Mahesh Rao spoke to them on")
    refused = (await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)], "send_as": "me"}, headers=admin)).json()
    assert refused["enrolled"] == 0
    enrolled = (await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(prospect)]}, headers=admin)).json()
    assert enrolled["enrolled"] == 1


async def test_people_on_a_merged_or_deleted_account_stay_out_of_the_people_tab_and_its_counts(api, db_session):
    rep_id = await make_user(db_session, role="sdr", name="Gone Rep")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [CALL, EMAIL])
    here = await make_prospect(db_session, await make_account(db_session, name="Still Here"), first_name="Hana", sdr_id=rep_id)
    winner = await make_account(db_session, name="Winner")
    merged = await make_prospect(db_session, await make_account(db_session, name="Merged Away", merged_into_id=winner), first_name="Mo", sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(here), str(merged)]}, headers=rep)
    people = (await api.get(f"/api/v2/sequences/{sequence_id}/people", headers=rep)).json()
    assert [row["prospect"]["id"] for row in people["items"]] == [str(here)] and people["counts"]["active"] == 1


async def test_the_people_tab_pages_through_everyone_and_its_counts_agree_with_the_header(api, db_session):
    rep_id = await make_user(db_session, role="sdr", name="Pager Rep")
    rep = bearer(token_for(rep_id, "sdr"))
    sequence_id = await live(api, rep, [CALL, EMAIL])
    account = await make_account(db_session, name="Pages Co")
    names = ["Ana", "Ben", "Cy", "Zoq", "Eli"]
    people = [await make_prospect(db_session, account, first_name=n, sdr_id=rep_id) for n in names]
    gone = await make_prospect(db_session, await make_account(db_session, name="Merged Away Pages", merged_into_id=account), first_name="Gone", sdr_id=rep_id)
    await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(p) for p in [*people, gone]]}, headers=rep)

    first = (await api.get(f"/api/v2/sequences/{sequence_id}/people", params={"limit": 2, "offset": 0}, headers=rep)).json()
    second = (await api.get(f"/api/v2/sequences/{sequence_id}/people", params={"limit": 2, "offset": 2}, headers=rep)).json()
    last = (await api.get(f"/api/v2/sequences/{sequence_id}/people", params={"limit": 2, "offset": 4}, headers=rep)).json()
    shown = [row["prospect"]["id"] for page in (first, second, last) for row in page["items"]]
    assert len(shown) == 5 and len(set(shown)) == 5 and str(gone) not in shown  # every person once, none from a gone account
    assert first["total"] == second["total"] == last["total"] == 5 and len(last["items"]) == 1
    # A search applies to everyone, not only the page: its total is the matches' and its page starts from the first of them. "Zoq" cannot occur in the hex of another prospect's made-up email, which the search also reads.
    found = (await api.get(f"/api/v2/sequences/{sequence_id}/people", params={"q": "Zoq", "limit": 2}, headers=rep)).json()
    assert found["total"] == 1 and found["items"][0]["prospect"]["name"].startswith("Zoq")
    # The header's count (the sequence detail) is the same as the tab's pills and total.
    detail = (await api.get(f"/api/v2/sequences/{sequence_id}", headers=rep)).json()
    assert sum(detail["people"].values()) == sum(first["counts"].values()) == 5


async def test_a_preview_is_signed_by_the_assigned_sdr_never_the_viewer_and_by_the_beacon_team_with_none(api, db_session):
    sdr_id = await make_user(db_session, role="sdr", name="Priya Nair")
    admin_id = await make_user(db_session, role="admin", name="Rakesh Kumar")
    await db_session.commit()
    admin = bearer(token_for(admin_id, "admin"))
    sequence_id = await live(api, admin, [EMAIL])
    account = await make_account(db_session, name="Acme")
    assigned = await make_prospect(db_session, account, first_name="Ada", sdr_id=sdr_id)
    nobody = await make_prospect(db_session, account, first_name="Bo", email="bo@acme.example")
    await db_session.commit()
    one = (await api.post(f"/api/v2/sequences/{sequence_id}/preview", json={"prospect_id": str(assigned)}, headers=admin)).json()
    two = (await api.post(f"/api/v2/sequences/{sequence_id}/preview", json={"prospect_id": str(nobody)}, headers=admin)).json()
    assert one["signed_as"] == "Priya Nair" and one["items"][0]["body"].endswith("Priya")
    assert two["signed_as"] == "The Beacon team" and two["items"][0]["body"].endswith("The Beacon team") and "Rakesh" not in two["items"][0]["body"]


async def test_an_admin_cannot_enrol_someone_they_dont_work_when_it_would_send_from_their_own_mailbox(api, db_session):
    sdr_id = await make_user(db_session, role="sdr", name="Priya Nair")
    admin_id = await make_user(db_session, role="admin", name="Rakesh Kumar")
    await db_session.commit()
    admin = bearer(token_for(admin_id, "admin"))
    sequence_id = await live(api, admin, [EMAIL])
    account = await make_account(db_session, name="Acme")
    owned = await make_prospect(db_session, account, first_name="Ada", sdr_id=sdr_id)
    nobody = await make_prospect(db_session, account, first_name="Bo", email="bo@acme.example")
    await db_session.commit()
    refused = await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(nobody)]}, headers=admin)
    assert refused.status_code == 422 and "Assign an SDR or AE to this prospect first" in refused.text
    checked = (await api.post(f"/api/v2/sequences/{sequence_id}/enroll/check", json={"prospect_ids": [str(nobody)]}, headers=admin)).json()
    assert checked[0]["ok"] is False and "own mailbox" in checked[0]["reason"]
    fine = await api.post(f"/api/v2/sequences/{sequence_id}/enroll", json={"prospect_ids": [str(owned)]}, headers=admin)
    assert fine.status_code == 200 and fine.json()["enrolled"] == 1  # sent as their SDR
