"""LinkedIn sending through Watchtower (spec 36): only approved words go, only inside the limits, and any warning stops that rep."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text

from app.api.v1.endpoints import linkedin_send as linkedin_routes
from app.core.exceptions import UnauthorizedError
from app.services.auth import decode_access_token
from gtm.modules.linkedin_send import events, health, queue, tokens, views
from gtm.modules.linkedin_send import settings as send_settings
from gtm.modules.linkedin_send.models import LinkedInSendHealthRecord, LinkedInSendItemRecord, LinkedInSendRepRecord
from gtm.modules.linkedin_send.schemas import SendEvent, SendLimits
from gtm.modules.outreach import actions, linkedin_rules, linkedin_touch, page
from gtm.modules.outreach.models import ContactLinkedInLinkRecord, OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences import views as sequence_views
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_outreach import company_for, connect_step, draft_of, email_step, enrolled, message_step, person, rep_actor, sequence_with

_q = LinkedInSendItemRecord
# A Tuesday, mid-morning in Los Angeles.
WORKING = datetime(2026, 11, 3, 18, 0)


@pytest.fixture(autouse=True)
def reachable(monkeypatch):
    """Tests run outside production, where nothing may reach anyone unless it's listed."""
    monkeypatch.setattr(queue, "may_reach", lambda address: True)


async def _campaign_step(session, rep: Actor, name: str = "Dana", *, steps=None, body: str = "Hi Dana, let's connect.") -> OutreachDraftRecord:
    company = await company_for(session, rep, name=f"{name}Co")
    contact = await person(session, rep, company, name)
    sequence = await sequence_with(session, rep, steps or [connect_step(), email_step(1)], name=f"Campaign {uuid.uuid4().hex[:6]}")
    await enrolled(session, rep, sequence, contact)
    draft = await draft_of(session, contact)
    draft.body, draft.generated_body, draft.opened_at = body, body, WORKING
    await session.flush()
    return draft


async def _approved(session, rep: Actor, name: str = "Dana", *, at: datetime = WORKING, **kwargs) -> OutreachDraftRecord:
    draft = await _campaign_step(session, rep, name, **kwargs)
    await actions.approve(session, rep, draft.id, at)
    return draft


async def _item(session, draft_id: uuid.UUID) -> LinkedInSendItemRecord | None:
    return await session.scalar(select(_q).where(_q.draft_id == draft_id).order_by(_q.approved_at.desc()).limit(1).execution_options(populate_existing=True))


async def _sent_earlier(session, rep: Actor, count: int, kind: str = "connect", at: datetime = WORKING) -> None:
    """Sent items, as Watchtower would leave them."""
    draft = await _campaign_step(session, rep, f"Past{uuid.uuid4().hex[:4]}")
    for _ in range(count):
        session.add(_q(id=uuid.uuid4(), rep_user_id=rep.user_id, contact_id=draft.contact_id, draft_id=draft.id, kind=kind, text="x", status="sent", approved_at=at, sent_at=at, attempts=1, created_at=at, updated_at=at))
    await session.flush()


# What goes on the queue


async def test_an_unapproved_step_is_never_handed_over(db_session):
    rep = await rep_actor(db_session)
    await _campaign_step(db_session, rep)
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []


async def test_an_approved_step_goes_with_exactly_the_approved_words(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep, body="Exactly these words.")
    items = await queue.next_items(db_session, rep.user_id, 10, WORKING)
    assert [(item["kind"], item["text"], item["contact_id"]) for item in items] == [("connect", "Exactly these words.", draft.contact_id)]
    assert (await _item(db_session, draft.id)).status == "picked"
    # Handed over once: a second look doesn't hand it over again.
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []


async def test_editing_after_approval_means_approving_again(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep, body="First words.")
    await actions.unapprove(db_session, rep, draft.id, WORKING)
    assert (await _item(db_session, draft.id)).status == "cancelled"
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    fresh = await draft_of(db_session, draft.contact_id)
    fresh.body = "Second words."
    await db_session.flush()
    await actions.approve(db_session, rep, draft.id, WORKING)
    assert [item["text"] for item in await queue.next_items(db_session, rep.user_id, 10, WORKING)] == ["Second words."]


async def test_it_cant_be_taken_back_while_watchtower_has_it(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    await queue.next_items(db_session, rep.user_id, 10, WORKING)
    for attempt in (actions.unapprove, actions.mark_sent, actions.skip, actions.discard):
        with pytest.raises(Unprocessable, match="Watchtower has this one"):
            await attempt(db_session, rep, draft.id, WORKING)


async def test_someone_watchtower_doesnt_send_for_keeps_the_manual_step(db_session):
    rep = await rep_actor(db_session)
    await db_session.execute(text("UPDATE linkedin_send_rep SET enabled = false WHERE user_id = :id"), {"id": rep.user_id})
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana")
    sequence = await sequence_with(db_session, rep, [connect_step(), email_step(1)])
    await enrolled(db_session, rep, sequence, contact)
    # The note is still written, to copy across, and nothing waits for Watchtower.
    assert sorted((await db_session.scalars(select(OutreachDraftRecord.channel).where(OutreachDraftRecord.contact_id == contact))).all()) == ["email", "linkedin_connect"]
    assert await db_session.scalar(select(_q.id).where(_q.contact_id == contact)) is None


async def test_no_linkedin_profile_stays_off_the_queue_and_says_why(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    (await db_session.get(ProspectRecord, draft.contact_id)).linkedin_url = None
    await db_session.flush()
    await actions.approve(db_session, rep, draft.id, WORKING)
    assert await _item(db_session, draft.id) is None
    assert "no LinkedIn profile" in (await db_session.get(OutreachDraftRecord, draft.id)).send_note


async def test_outside_production_it_only_queues_for_a_listed_address(db_session, monkeypatch):
    monkeypatch.setattr(queue, "may_reach", lambda address: False)
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    assert await _item(db_session, draft.id) is None


# Switches


async def test_the_kill_switch_stops_every_rep(db_session):
    rep = await rep_actor(db_session)
    await _approved(db_session, rep)
    row = await send_settings.row_of(db_session)
    row.settings = {**row.settings, "enabled": False}
    await db_session.flush()
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    assert (await views.config_for(db_session, rep.user_id, None, None, WORKING)).enabled is False


async def test_a_rep_switched_off_gets_nothing(db_session):
    rep = await rep_actor(db_session)
    await _approved(db_session, rep)
    await views.save_rep(db_session, rep.user_id, False, None, WORKING)
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []


@pytest.mark.parametrize("moment", [datetime(2026, 11, 3, 13, 0), datetime(2026, 11, 4, 3, 0), datetime(2026, 11, 7, 18, 0)], ids=["before hours", "after hours", "saturday"])
async def test_nothing_goes_outside_working_hours(db_session, moment):
    rep = await rep_actor(db_session)
    await _approved(db_session, rep)
    await views.config_for(db_session, rep.user_id, "America/Los_Angeles", None, WORKING)
    assert await queue.next_items(db_session, rep.user_id, 10, moment) == []


async def test_a_new_rep_starts_off_and_the_switch_starts_off(db_session):
    assert (await send_settings.load(db_session))["enabled"] is False
    rep = await make_user(db_session, role="sdr")
    assert await send_settings.sending_on(db_session, rep) is False
    view = await views.for_me(db_session, rep, WORKING)
    assert view.on is False and view.mode == "auto"


# Limits


async def test_the_sixteenth_request_of_the_day_waits(db_session):
    rep = await rep_actor(db_session)
    await _sent_earlier(db_session, rep, 14)
    first = await _approved(db_session, rep, "One")
    second = await _approved(db_session, rep, "Two", at=WORKING + timedelta(seconds=1))
    items = await queue.next_items(db_session, rep.user_id, 10, WORKING)
    assert [item["contact_id"] for item in items] == [first.contact_id]
    assert (await _item(db_session, second.id)).status == "approved"
    # What Watchtower holds counts, so a second look doesn't go over.
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    next_day = WORKING + timedelta(days=1)
    await queue.acknowledge(db_session, rep.user_id, items[0]["item_id"], "sent", None, WORKING, None, WORKING)
    assert [item["contact_id"] for item in await queue.next_items(db_session, rep.user_id, 10, next_day)] == [second.contact_id]


async def test_the_weekly_limit_holds_across_days(db_session):
    rep = await rep_actor(db_session)
    await _sent_earlier(db_session, rep, 70, at=WORKING - timedelta(days=1))
    await _approved(db_session, rep)
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []


async def test_too_many_pending_invitations_stop_requests_but_not_messages(db_session):
    rep = await rep_actor(db_session)
    row = await send_settings.row_of(db_session)
    row.settings = {**row.settings, "pending_invite_cap": 1}
    connect = await _approved(db_session, rep, "Connect")
    await linkedin_touch.set_link(db_session, connect.contact_id, rep.user_id, "pending", WORKING)
    company = await company_for(db_session, rep, name="MessageCo")
    other = await person(db_session, rep, company, "Mo")
    await linkedin_touch.set_link(db_session, other, rep.user_id, "connected", WORKING)
    sequence = await sequence_with(db_session, rep, [message_step(), email_step(1)], name="Messages")
    await enrolled(db_session, rep, sequence, other)
    message = await draft_of(db_session, other)
    message.body = "Thanks for connecting."
    await db_session.flush()
    await actions.approve(db_session, rep, message.id, WORKING)
    assert [item["kind"] for item in await queue.next_items(db_session, rep.user_id, 10, WORKING)] == ["message"]


def test_stored_limits_never_pass_the_hard_maximums():
    limits = send_settings.limits_in({"daily_connect_cap": 500, "weekly_connect_cap": 500, "daily_message_cap": 500, "min_delay_s": 1, "max_delay_s": 2})
    assert (limits["daily_connect_cap"], limits["weekly_connect_cap"], limits["daily_message_cap"], limits["min_delay_s"]) == (25, 90, 40, 30)


def test_the_settings_form_refuses_a_limit_past_its_maximum():
    with pytest.raises(ValueError):
        SendLimits(enabled=True, daily_connect_cap=26, weekly_connect_cap=70, daily_message_cap=30, min_delay_s=45, max_delay_s=120, hours_start="08:00", hours_end="18:00", pending_invite_cap=400)
    with pytest.raises(Unprocessable):
        send_settings.checked({"enabled": True, "daily_connect_cap": 15, "weekly_connect_cap": 70, "daily_message_cap": 30, "min_delay_s": 90, "max_delay_s": 60, "hours_start": "08:00", "hours_end": "18:00", "pending_invite_cap": 400})


# What comes back


async def test_sent_logs_the_activity_and_moves_the_campaign_on(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep, body="Let's connect.")
    item_id = (await queue.next_items(db_session, rep.user_id, 10, WORKING))[0]["item_id"]
    await queue.acknowledge(db_session, rep.user_id, item_id, "sent", None, WORKING, None, WORKING)
    fresh = await db_session.get(OutreachDraftRecord, draft.id, populate_existing=True)
    assert fresh.status == "sent"
    contact = await db_session.get(ProspectRecord, draft.contact_id, populate_existing=True)
    assert contact.linkedin_status == "sent"
    logged = (await db_session.execute(text("SELECT type, content, created_by_id, metadata FROM activities WHERE contact_id = :c AND type = 'linkedin'"), {"c": draft.contact_id})).one()
    assert (logged.content, logged.created_by_id, logged.metadata["via"]) == ("Let's connect.", rep.user_id, "watchtower")
    link = await db_session.scalar(select(ContactLinkedInLinkRecord).where(ContactLinkedInLinkRecord.contact_id == draft.contact_id))
    assert link.status == "pending"
    assert (await draft_of(db_session, draft.contact_id)).channel == "email"
    # A second report of the same send does nothing.
    await queue.acknowledge(db_session, rep.user_id, item_id, "sent", None, WORKING, None, WORKING)
    assert await db_session.scalar(text("SELECT count(*) FROM activities WHERE contact_id = :c AND type = 'linkedin'"), {"c": draft.contact_id}) == 1


async def test_a_send_cant_be_reported_for_something_never_handed_over(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    item = await _item(db_session, draft.id)
    with pytest.raises(Unprocessable):
        await queue.acknowledge(db_session, rep.user_id, item.id, "sent", None, WORKING, None, WORKING)


async def test_another_reps_item_isnt_theirs_to_report(db_session):
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    with pytest.raises(NotFound):
        await queue.acknowledge(db_session, other.user_id, (await _item(db_session, draft.id)).id, "skipped_by_rep", None, None, None, WORKING)


@pytest.mark.parametrize(("status", "words"), [("not_connected", "no Connect"), ("profile_not_found", "profile not found"), ("skipped_by_rep", "Send wasn't clicked"), ("blocked", "stopped this one")])
async def test_a_final_answer_waits_for_the_rep_with_the_reason(db_session, status, words):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    item_id = (await queue.next_items(db_session, rep.user_id, 10, WORKING))[0]["item_id"]
    await queue.acknowledge(db_session, rep.user_id, item_id, status, "why", None, None, WORKING)
    fresh = await db_session.get(OutreachDraftRecord, draft.id, populate_existing=True)
    assert (fresh.status, fresh.delivery_state) == ("approved", "needs_you") and words in fresh.reason_text
    # The step waits for their answer rather than closing by itself.
    run = await db_session.get(RunRecord, draft.run_id, populate_existing=True)
    assert run.status == "waiting"
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []


async def test_already_connected_records_it_and_moves_on(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep, steps=[connect_step(), message_step(1)])
    item_id = (await queue.next_items(db_session, rep.user_id, 10, WORKING))[0]["item_id"]
    await queue.acknowledge(db_session, rep.user_id, item_id, "already_connected", None, None, None, WORKING)
    assert (await db_session.get(ProspectRecord, draft.contact_id, populate_existing=True)).linkedin_status == "accepted"
    assert (await draft_of(db_session, draft.contact_id)).channel == "linkedin_message"


async def test_a_limit_waits_for_tomorrow_and_isnt_a_try(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    item_id = (await queue.next_items(db_session, rep.user_id, 10, WORKING))[0]["item_id"]
    await queue.acknowledge(db_session, rep.user_id, item_id, "limit_reached", None, None, None, WORKING)
    fresh = await db_session.get(OutreachDraftRecord, draft.id, populate_existing=True)
    item = await _item(db_session, draft.id)
    assert (fresh.status, fresh.delivery_state) == ("approved", "queued") and "limit is used up" in fresh.reason_text
    assert (item.status, item.attempts) == ("approved", 0) and item.not_before > WORKING + timedelta(hours=6)
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []


async def test_a_failure_goes_again_half_an_hour_on_up_to_three_tries_then_its_the_reps(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    item_id = (await queue.next_items(db_session, rep.user_id, 10, WORKING))[0]["item_id"]
    at = WORKING
    for attempt in (1, 2):
        await queue.acknowledge(db_session, rep.user_id, item_id, "failed", "button missing", None, None, at)
        item = await _item(db_session, draft.id)
        fresh = await db_session.get(OutreachDraftRecord, draft.id, populate_existing=True)
        assert (item.status, item.attempts, item.not_before) == ("approved", attempt, at + timedelta(minutes=30))
        assert (fresh.delivery_state, fresh.next_attempt_at) == ("retrying", at + timedelta(minutes=30))
        assert await queue.next_items(db_session, rep.user_id, 10, at + timedelta(minutes=29)) == []
        at += timedelta(minutes=30)
        assert [row["item_id"] for row in await queue.next_items(db_session, rep.user_id, 10, at)] == [item_id]
    await queue.acknowledge(db_session, rep.user_id, item_id, "failed", "again", None, None, at)
    fresh = await db_session.get(OutreachDraftRecord, draft.id, populate_existing=True)
    assert (await _item(db_session, draft.id)).status == "failed"
    assert (fresh.status, fresh.delivery_state) == ("approved", "needs_you")


async def test_a_retry_near_the_end_of_the_day_waits_for_the_next_working_morning(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    # A Friday, 5:45 pm in Los Angeles.
    friday_evening = datetime(2026, 11, 7, 1, 45)
    item_id = (await queue.next_items(db_session, rep.user_id, 10, friday_evening))[0]["item_id"]
    await queue.acknowledge(db_session, rep.user_id, item_id, "failed", "button missing", None, None, friday_evening)
    item = await _item(db_session, draft.id)
    assert item.not_before == datetime(2026, 11, 9, 16, 0)


async def test_three_failures_in_a_row_pause_the_rep(db_session):
    rep = await rep_actor(db_session)
    for name in ("One", "Two", "Three"):
        await _approved(db_session, rep, name)
    items = await queue.next_items(db_session, rep.user_id, 10, WORKING)
    for item in items:
        await queue.acknowledge(db_session, rep.user_id, item["item_id"], "failed", "no button", None, None, WORKING)
    row = await db_session.get(LinkedInSendRepRecord, rep.user_id, populate_existing=True)
    assert row.paused_until == WORKING + timedelta(hours=24)
    assert await db_session.scalar(select(LinkedInSendHealthRecord.type).where(LinkedInSendHealthRecord.rep_user_id == rep.user_id)) == "failures"


# Warnings


async def test_a_warning_pauses_that_rep_for_a_day_and_tells_them_and_annie(db_session, monkeypatch):
    told = []

    async def tell(session, rep_id, name, reason, until, now):
        told.append((rep_id, reason, until))
        return 1

    monkeypatch.setattr(health.notification_events, "linkedin_paused", tell)
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    draft = await _approved(db_session, rep, "Held")
    await _approved(db_session, other, "Other")
    await queue.next_items(db_session, rep.user_id, 10, WORKING)
    await health.report(db_session, rep.user_id, "captcha", "Security check", WORKING, WORKING)
    await db_session.flush()
    assert told == [(rep.user_id, "LinkedIn asked for a CAPTCHA. Watchtower: Security check.", WORKING + timedelta(hours=24))]
    # What it held goes back on the queue, and only this rep stops.
    assert (await _item(db_session, draft.id)).status == "approved"
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING + timedelta(hours=23)) == []
    assert len(await queue.next_items(db_session, other.user_id, 10, WORKING)) == 1
    assert (await views.config_for(db_session, rep.user_id, None, None, WORKING)).paused_until.replace(tzinfo=None) == WORKING + timedelta(hours=24)
    tomorrow = WORKING + timedelta(hours=25)
    assert len(await queue.next_items(db_session, rep.user_id, 10, tomorrow)) == 1


async def test_the_paused_rule_reaches_the_rep_and_annie(db_session):
    recipients = await db_session.scalar(text("SELECT recipients FROM notification_rules WHERE key = 'linkedin_paused'"))
    assert recipients == {"owner": True, "emails": ["annie@beacon.li"]}


# Read back from LinkedIn


async def _waiting_on_acceptance(session, rep: Actor) -> tuple[uuid.UUID, EnrollmentRecord]:
    company = await company_for(session, rep, name="AcceptCo")
    contact = await person(session, rep, company, "Dana", linkedin_url="https://www.linkedin.com/in/dana-accept/")
    await linkedin_touch.set_link(session, contact, rep.user_id, "pending", WORKING)
    sequence = await sequence_with(session, rep, [message_step(), email_step(1), email_step(1)], name="After accept")
    enrollment = await enrolled(session, rep, sequence, contact)
    return contact, enrollment


async def test_a_message_waits_for_the_acceptance_without_holding_up_the_emails(db_session):
    rep = await rep_actor(db_session)
    contact, enrollment = await _waiting_on_acceptance(db_session, rep)
    runs = (await db_session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id).order_by(RunRecord.step_number))).all()
    assert [(run.kind, run.status, run.outcome) for run in runs] == [("linkedin", "skipped", linkedin_rules.WAITING_ACCEPT), ("email", "waiting", None)]
    assert (await draft_of(db_session, contact)).channel == "email"


async def _first_step(session, rep: Actor, enrollment: EnrollmentRecord) -> tuple[Any, ...]:
    run = (await sequence_views.enrollment_view(session, enrollment)).runs[0]
    counted = next(item for item in (await sequence_views.results(session, rep, enrollment.sequence_id)).steps if item.number == 1)
    return run.status, run.status_label, run.due_at, run.done_at, counted.waiting, counted.skipped


async def test_a_message_waiting_on_an_acceptance_reads_as_waiting_until_they_accept(db_session):
    rep = await rep_actor(db_session)
    contact, enrollment = await _waiting_on_acceptance(db_session, rep)
    assert await _first_step(db_session, rep, enrollment) == ("waiting", "Waiting for acceptance", None, None, 1, 0)

    # A message still marked this way once they've accepted is queued behind the earlier one that came back.
    await linkedin_touch.set_link(db_session, contact, rep.user_id, "connected", WORKING)
    seen = await _first_step(db_session, rep, enrollment)
    assert (seen[0], seen[1], seen[4], seen[5]) == ("waiting", "After the earlier message", 1, 0)


async def test_a_message_waiting_on_an_acceptance_stops_waiting_when_the_campaign_ends(db_session):
    rep = await rep_actor(db_session)
    _contact, enrollment = await _waiting_on_acceptance(db_session, rep)
    await engine.end(db_session, enrollment, "removed", now=WORKING)
    assert (await _first_step(db_session, rep, enrollment))[0] == "skipped"


async def test_an_acceptance_makes_the_next_message_due_that_day(db_session):
    rep = await rep_actor(db_session)
    contact, enrollment = await _waiting_on_acceptance(db_session, rep)
    event = SendEvent(type="accepted", linkedin_url="https://linkedin.com/in/Dana-Accept", at=WORKING.isoformat(), external_id="inv-1")
    assert await events.take_in(db_session, rep.user_id, [event], WORKING) == {"taken": 1, "duplicates": 0, "unmatched": 0}
    assert (await db_session.get(ProspectRecord, contact, populate_existing=True)).linkedin_status == "accepted"
    # Their move, not a touch from us: it mustn't read as the rep chasing them.
    assert await db_session.scalar(text("SELECT count(*) FROM activities WHERE contact_id = :c AND type = 'linkedin'"), {"c": contact}) == 0
    message = await db_session.scalar(select(OutreachDraftRecord).where(OutreachDraftRecord.contact_id == contact, OutreachDraftRecord.channel == "linkedin_message"))
    run = await db_session.get(RunRecord, message.run_id, populate_existing=True)
    assert (message.status, run.status, run.due_at) == ("draft", "waiting", WORKING)
    # Read twice, it's handled once.
    assert await events.take_in(db_session, rep.user_id, [event], WORKING) == {"taken": 0, "duplicates": 1, "unmatched": 0}
    assert await db_session.scalar(text("SELECT count(*) FROM outreach_draft WHERE contact_id = :c AND channel = 'linkedin_message'"), {"c": contact}) == 1

    # Sending it ends that step alone: the campaign has already moved past it.
    before = await db_session.scalar(text("SELECT count(*) FROM sequence_step_runs WHERE enrollment_id = :e"), {"e": enrollment.id})
    message.body, message.opened_at = "Thanks for accepting.", WORKING
    await db_session.flush()
    await actions.approve(db_session, rep, message.id, WORKING)
    item_id = (await queue.next_items(db_session, rep.user_id, 10, WORKING))[0]["item_id"]
    await queue.acknowledge(db_session, rep.user_id, item_id, "sent", None, WORKING, None, WORKING)
    assert await db_session.scalar(text("SELECT count(*) FROM sequence_step_runs WHERE enrollment_id = :e"), {"e": enrollment.id}) == before
    assert (await db_session.get(RunRecord, message.run_id, populate_existing=True)).status == "done"


async def test_a_reply_stops_the_campaign(db_session):
    rep = await rep_actor(db_session)
    contact, enrollment = await _waiting_on_acceptance(db_session, rep)
    event = SendEvent(type="reply", linkedin_url="https://www.linkedin.com/in/dana-accept/", text="Not right now, thanks.", at=WORKING.isoformat(), external_id="msg-1")
    await events.take_in(db_session, rep.user_id, [event], WORKING)
    fresh = await db_session.get(EnrollmentRecord, enrollment.id, populate_existing=True)
    assert fresh.status in ("stopped", "paused")
    logged = (await db_session.execute(text("SELECT content, metadata, created_by_id FROM activities WHERE contact_id = :c AND type = 'linkedin'"), {"c": contact})).one()
    assert logged.content == "Not right now, thanks." and logged.metadata["event"] == "reply_received" and logged.created_by_id is None
    assert (await db_session.get(ProspectRecord, contact, populate_existing=True)).linkedin_status == "follow_up"
    assert (await views.for_contact(db_session, contact)).label == "Replied"


async def test_someone_not_in_the_crm_is_counted_and_left_alone(db_session):
    rep = await rep_actor(db_session)
    event = SendEvent(type="accepted", linkedin_url="https://www.linkedin.com/in/nobody-here/", external_id="inv-9")
    assert await events.take_in(db_session, rep.user_id, [event], WORKING) == {"taken": 0, "duplicates": 0, "unmatched": 1}


# Over time


async def test_taken_and_never_answered_goes_back_on_the_queue(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    await queue.next_items(db_session, rep.user_id, 10, WORKING)
    await queue.sweep(db_session, WORKING + timedelta(minutes=10))
    assert (await _item(db_session, draft.id)).status == "picked"
    await queue.sweep(db_session, WORKING + timedelta(minutes=31))
    assert (await _item(db_session, draft.id)).status == "approved"


async def test_unsent_after_three_working_days_goes_back_to_the_rep(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    assert await queue.sweep(db_session, WORKING + timedelta(days=2)) == 0
    # Tuesday to Friday is three working days.
    assert await queue.sweep(db_session, WORKING + timedelta(days=3)) == 1
    fresh = await db_session.get(OutreachDraftRecord, draft.id, populate_existing=True)
    assert fresh.status == "draft" and fresh.send_note.startswith("Not marked sent in 3 working days")
    assert (await _item(db_session, draft.id)).status == "cancelled"
    await actions.approve(db_session, rep, draft.id, WORKING + timedelta(days=3))
    assert (await _item(db_session, draft.id)).status == "approved"


# The token


def test_watchtowers_token_isnt_a_crm_session():
    user = uuid.uuid4()
    token, expires = tokens.issue(user, datetime.utcnow())
    assert tokens.read(token) == user and expires > datetime.utcnow()
    assert decode_access_token(token) is None
    assert tokens.read("nonsense") is None


async def test_the_routes_take_only_watchtowers_token(api, db_session):
    rep = await rep_actor(db_session)
    await db_session.commit()
    session_token = token_for(rep.user_id, "ae")
    scoped, _ = tokens.issue(rep.user_id, datetime.utcnow())
    assert await linkedin_routes._rep(db_session, f"Bearer {scoped}") == rep.user_id
    for refused in (None, "Bearer nonsense", f"Bearer {session_token}"):
        with pytest.raises(UnauthorizedError):
            await linkedin_routes._rep(db_session, refused)
    # It opens nothing else.
    assert (await api.get("/api/v2/me", headers=bearer(session_token))).status_code == 200
    assert (await api.get("/api/v2/me", headers=bearer(scoped))).status_code == 401


async def test_a_deactivated_rep_loses_watchtower_at_once(db_session):
    rep = await rep_actor(db_session)
    scoped, _ = tokens.issue(rep.user_id, datetime.utcnow())
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :id"), {"id": rep.user_id})
    await db_session.flush()
    db_session.expire_all()
    with pytest.raises(UnauthorizedError):
        await linkedin_routes._rep(db_session, f"Bearer {scoped}")


# The screens


async def test_review_and_send_shows_where_a_step_has_got(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    built = await page.build(db_session, rep, None, "America/Los_Angeles", WORKING)
    assert built.watchtower_on is True
    assert [(card.id, card.watchtower) for card in built.waiting_for_watchtower] == [(draft.id, "Waiting")]
    assert built.approved == []
    item_id = (await queue.next_items(db_session, rep.user_id, 10, WORKING))[0]["item_id"]
    await queue.acknowledge(db_session, rep.user_id, item_id, "sent", None, WORKING, None, WORKING)
    assert (await page.card_of(db_session, draft.id)).watchtower == "Sent"
    await linkedin_touch.set_link(db_session, draft.contact_id, rep.user_id, "connected", WORKING)
    assert (await page.card_of(db_session, draft.id)).watchtower == "Accepted"


async def test_my_day_says_to_open_linkedin_only_when_it_helps(db_session):
    rep = await rep_actor(db_session)
    assert (await views.for_me(db_session, rep.user_id, WORKING)).open_linkedin is False
    await _approved(db_session, rep)
    assert (await views.for_me(db_session, rep.user_id, WORKING)).open_linkedin is True
    await views.config_for(db_session, rep.user_id, "America/Los_Angeles", None, WORKING)
    assert (await views.for_me(db_session, rep.user_id, WORKING + timedelta(minutes=30))).open_linkedin is False
    assert (await views.for_me(db_session, rep.user_id, WORKING + timedelta(minutes=61))).open_linkedin is True
    assert (await views.for_me(db_session, rep.user_id, datetime(2026, 11, 7, 18, 0))).open_linkedin is False


async def test_the_prospect_page_shows_the_exact_words_sent(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep, body="These exact words.")
    assert (await views.for_contact(db_session, draft.contact_id)).label == "Not sent"
    item_id = (await queue.next_items(db_session, rep.user_id, 10, WORKING))[0]["item_id"]
    await queue.acknowledge(db_session, rep.user_id, item_id, "sent", None, WORKING, None, WORKING)
    view = await views.for_contact(db_session, draft.contact_id)
    assert view.label == "Request sent" and [(step.text, step.status) for step in view.steps] == [("These exact words.", "sent")]


async def test_settings_show_each_reps_counts_and_warnings(db_session):
    rep = await rep_actor(db_session)
    await _sent_earlier(db_session, rep, 2)
    await health.report(db_session, rep.user_id, "warning", "Unusual activity", WORKING, WORKING)
    view = await views.overview(db_session, can_edit=True, now=WORKING)
    mine = next(person for person in view.people if person.user.id == rep.user_id)
    assert (mine.connects_today, mine.connects_week, mine.enabled, mine.mode) == (2, 2, True, "auto")
    assert mine.pause_reason == "LinkedIn showed a warning. Watchtower: Unusual activity." and [warning.type for warning in mine.warnings] == ["warning"]
    assert view.hard_max["daily_connect_cap"] == 25


async def test_a_rep_on_a_watchtower_that_only_reads_gets_nothing_queued_at_approval_and_one_that_sends_keeps_the_queue(db_session):
    from gtm.modules.linkedin_send import settings as _settings

    reads, sends = await rep_actor(db_session), await rep_actor(db_session)
    for rep, client in ((reads, "watchtower/0.4.6"), (sends, "watchtower/0.3.8")):
        who = await _settings.rep_of(db_session, rep.user_id)
        who.last_client, who.last_poll_at = client, WORKING
    await db_session.flush()
    assert (await _settings.sends_for(db_session, reads.user_id), await _settings.sends_for(db_session, sends.user_id)) == (False, True)
    assert await _settings.sending_on(db_session, reads.user_id)  # the switch itself is unchanged: it still decides how the sequence treats the step
    quiet, queued = await _approved(db_session, reads), await _approved(db_session, sends, "Omar")
    assert await _item(db_session, quiet.id) is None and (await _item(db_session, queued.id)).status == "approved"
    # steps approved and queued before stay as they are: nothing here rewrites an existing item
    assert quiet.status == "approved" and queued.status == "approved"
