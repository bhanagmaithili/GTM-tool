"""Send now (spec 43): within a minute whatever the time is where they are, and every other rule still holds."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.linkedin_send import queue
from gtm.modules.linkedin_send import settings as send_settings
from gtm.modules.outreach import send_now
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord, SendAttemptRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, _item
from tests.gtm.test_gtm_outreach_sending import FakeGmail, approved, fresh, moment, reachable, scene, tick, workspace_in_utc, written  # noqa: F401

_d = OutreachDraftRecord


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


@pytest.fixture(autouse=True)
def reachable_on_linkedin(monkeypatch):
    monkeypatch.setattr(queue, "may_reach", lambda address: True)


async def _in_new_york(session, rep, first="Jane"):
    """Someone in New York, so a UTC evening is after hours there."""
    return await scene(session, first=first, rep=rep, timezone="America/New_York") if rep else await scene(session, first=first, timezone="America/New_York")


async def test_it_goes_within_a_minute_outside_their_hours_once_confirmed(db_session, gmail):
    rep, contact, _ = await _in_new_york(db_session, None)
    late = moment(hour=23)  # 6 pm in New York, after their 17:30.
    draft = await approved(db_session, rep, contact, late)
    await tick(db_session, gmail, late)
    assert gmail.sent == []
    with pytest.raises(Unprocessable, match="after hours"):
        await send_now.send(db_session, rep, draft.id, approve=False, after_hours_ok=False, now=late)
    await send_now.send(db_session, rep, draft.id, approve=False, after_hours_ok=True, now=late)
    assert (await tick(db_session, gmail, late))["sent"] == 1
    await fresh(db_session, draft)
    assert draft.status == "sent" and draft.reason_text == "Sent now by Ada, outside their hours."
    attempt = await db_session.scalar(select(SendAttemptRecord).where(SendAttemptRecord.step_id == draft.id))
    assert (attempt.override, attempt.pressed_by) == (True, rep.user_id)


async def test_approve_and_send_now_inside_their_hours_needs_no_question(db_session, gmail):
    rep, contact, _ = await _in_new_york(db_session, None)
    at = moment(hour=15)  # 10 am in New York.
    draft = await written(db_session, contact, "Hello Jane", "Quick question")
    await send_now.send(db_session, rep, draft.id, approve=True, after_hours_ok=False, now=at)
    await fresh(db_session, draft)
    assert (draft.status, draft.scheduled_for, draft.reason_code) == ("scheduled", at, "send_now")
    assert (await tick(db_session, gmail, at))["sent"] == 1


async def test_it_doesnt_wait_for_the_gap_but_its_still_one_a_minute(db_session, gmail):
    rep, contact, _ = await _in_new_york(db_session, None)
    _, other, _ = await scene(db_session, first="Sam", rep=rep, timezone="America/New_York")
    at = moment(hour=15)
    first = await approved(db_session, rep, contact, at)
    second = await approved(db_session, rep, other, at)
    for one in (first, second):
        await send_now.send(db_session, rep, one.id, approve=False, after_hours_ok=False, now=at)
    for inbox in (await db_session.scalars(select(OutreachInboxRecord).where(OutreachInboxRecord.user_id == rep.user_id))).all():
        inbox.next_send_at = at + timedelta(minutes=5)
    await db_session.flush()
    assert (await tick(db_session, gmail, at))["sent"] >= 1
    await fresh(db_session, first)
    await fresh(db_session, second)
    assert {first.status, second.status} <= {"sent", "scheduled"}


async def test_the_inbox_limit_still_holds(db_session, gmail):
    rep, contact, _ = await _in_new_york(db_session, None)
    at = moment(hour=15)
    draft = await approved(db_session, rep, contact, at)
    for inbox in (await db_session.scalars(select(OutreachInboxRecord).where(OutreachInboxRecord.user_id == rep.user_id))).all():
        inbox.sent_today, inbox.counted_on, inbox.daily_cap = 30, at.date(), 30
    await db_session.flush()
    with pytest.raises(Unprocessable, match="Send manually"):
        await send_now.send(db_session, rep, draft.id, approve=False, after_hours_ok=True, now=at)
    assert (await tick(db_session, gmail, at))["sent"] == 0


@pytest.mark.parametrize(("fields", "words"), [({"do_not_contact": True}, "do not contact"), ({"email_status": "bounced"}, "ask an admin to validate it")])
async def test_do_not_contact_and_a_bounce_cant_be_sent_now(db_session, gmail, fields, words):
    rep, contact, _ = await _in_new_york(db_session, None)
    at = moment(hour=15)
    draft = await approved(db_session, rep, contact, at)
    person = await db_session.get(ProspectRecord, contact)
    for key, value in fields.items():
        setattr(person, key, value)
    await db_session.flush()
    with pytest.raises(Unprocessable, match=words):
        await send_now.send(db_session, rep, draft.id, approve=False, after_hours_ok=True, now=at)


async def test_an_admin_can_turn_off_sending_outside_their_hours(db_session, gmail):
    rep, contact, _ = await _in_new_york(db_session, None)
    late = moment(hour=23)
    draft = await approved(db_session, rep, contact, late)
    await db_session.execute(text("""UPDATE sequence_settings SET settings = jsonb_set(COALESCE(settings, '{}'::jsonb), '{outreach}', COALESCE(settings->'outreach', '{}'::jsonb) || '{"send_now_outside_hours": false}'::jsonb) WHERE id = 1"""))
    with pytest.raises(Unprocessable, match="turned off"):
        await send_now.send(db_session, rep, draft.id, approve=False, after_hours_ok=True, now=late)
    await send_now.send(db_session, rep, draft.id, approve=False, after_hours_ok=False, now=moment(hour=15, days=7))


async def test_if_it_cant_go_now_after_all_it_goes_at_its_proper_time(db_session, gmail):
    rep, contact, _ = await _in_new_york(db_session, None)
    late = moment(hour=23)
    draft = await approved(db_session, rep, contact, late)
    await send_now.send(db_session, rep, draft.id, approve=False, after_hours_ok=True, now=late)
    for inbox in (await db_session.scalars(select(OutreachInboxRecord).where(OutreachInboxRecord.user_id == rep.user_id))).all():
        inbox.sent_today, inbox.counted_on, inbox.daily_cap = 30, late.date(), 30
    await db_session.flush()
    await tick(db_session, gmail, late)
    await fresh(db_session, draft)
    assert draft.send_now_at is None and draft.status == "approved"


# LinkedIn


async def test_a_linkedin_step_goes_first_and_outside_their_hours(db_session):
    from tests.gtm.test_gtm_outreach import rep_actor

    rep = await rep_actor(db_session)
    first = await _approved(db_session, rep, "First")
    pressed = await _approved(db_session, rep, "Pressed")
    evening = WORKING + timedelta(hours=8)  # 6 pm in Los Angeles, after their hours.
    (await send_settings.rep_of(db_session, rep.user_id)).last_poll_at = evening
    await db_session.flush()
    assert await queue.next_items(db_session, rep.user_id, 10, evening) == []
    await send_now.send(db_session, rep, pressed.id, approve=False, after_hours_ok=False, now=evening)
    [handed] = await queue.next_items(db_session, rep.user_id, 10, evening, send_now_only=True)
    assert (handed["contact_id"], handed["send_now"]) == (pressed.contact_id, True)
    assert (await _item(db_session, first.id)).status == "approved"
    await queue.acknowledge(db_session, rep.user_id, handed["item_id"], "sent", None, evening, None, evening, client="watchtower/0.3.4")
    attempt = await db_session.scalar(select(SendAttemptRecord).where(SendAttemptRecord.queue_item_id == handed["item_id"]))
    assert (attempt.override, attempt.pressed_by) == (True, rep.user_id)


async def test_in_hours_it_goes_before_the_rest(db_session):
    from tests.gtm.test_gtm_outreach import rep_actor

    rep = await rep_actor(db_session)
    await _approved(db_session, rep, "First")
    pressed = await _approved(db_session, rep, "Pressed")
    (await send_settings.rep_of(db_session, rep.user_id)).last_poll_at = WORKING
    await db_session.flush()
    await send_now.send(db_session, rep, pressed.id, approve=False, after_hours_ok=False, now=WORKING)
    items = await queue.next_items(db_session, rep.user_id, 1, WORKING)
    assert [item["contact_id"] for item in items] == [pressed.contact_id]


async def test_not_when_watchtower_isnt_running(db_session):
    from tests.gtm.test_gtm_outreach import rep_actor

    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    with pytest.raises(Unprocessable, match="isn't running"):
        await send_now.send(db_session, rep, draft.id, approve=False, after_hours_ok=False, now=WORKING + timedelta(days=3))
    row = await send_settings.rep_of(db_session, rep.user_id)
    # A pause left in the old column is ignored: Send now goes to the front of the queue.
    row.last_poll_at, row.paused_until = WORKING, WORKING + timedelta(hours=24)
    await db_session.flush()
    await send_now.send(db_session, rep, draft.id, approve=False, after_hours_ok=False, now=WORKING)
    assert len(await queue.next_items(db_session, rep.user_id, 10, WORKING, send_now_only=True)) == 1
