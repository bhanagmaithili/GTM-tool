"""R20 (Rakesh, 14 Nov 2026): a LinkedIn reply read from Messaging is recorded as the prospect's reply, with its text, only for an exact address match."""
from __future__ import annotations

import logging
from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.analytics import reach
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.linkedin_send import events, labels, suggestions, watching
from gtm.modules.linkedin_send.read_schemas import MonitorBody, MonitorConversation
from gtm.modules.linkedin_send.schemas import SendEvent
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.watchtower.matching import person_key
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_linkedin_send import WORKING, _campaign_step, reachable  # noqa: F401
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_watchtower_read_only import THREAD, _acme, _activities, _contact, _message_step, _no_address

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("verify_off")]
SECRET = "Secret pricing words 7731 for the pilot"
SEEN = WORKING.replace(hour=15)
MEMBER = "https://www.linkedin.com/in/ACoAAyyyyyyyyyyyyyyy"


def _body(url, *, messages=(), new_received=(), name=None, headline=None, kind=None, seen=SEEN, **more) -> MonitorBody:
    return MonitorBody(conversations=[MonitorConversation(thread_url=THREAD, person_url=url, person_url_kind=kind, person_name=name, headline=headline, observed_at=seen.isoformat(), messages=list(messages), new_received=list(new_received), **more)])


def _received(label="Today", words=SECRET):
    return {"direction": "received", "sent_label": label, "text": words}


async def _replies(session, contact_id):
    return [(words, meta) for words, meta in await _activities(session, contact_id) if meta.get("event") == "reply_received"]


async def _setup(session):
    rep = await rep_actor(session)
    contact = await _contact(session, await _campaign_step(session, rep))
    return rep, contact


async def test_an_address_matched_received_message_becomes_one_reply_on_the_labels_day_and_repeat_reads_add_none(db_session):
    rep, contact = await _setup(db_session)

    for _ in range(3):
        await watching.monitor(db_session, rep.user_id, _body(contact.linkedin_url, messages=[_received("Nov 1")]), SEEN)

    [(words, meta)] = await _replies(db_session, contact.id)
    assert words == SECRET
    assert (meta["channel"], meta["via"], meta["event_type"]) == ("linkedin", "watchtower-monitor", "reply_received")
    created = (await db_session.execute(text("SELECT created_at, created_by_id FROM activities WHERE contact_id = :id AND metadata->>'event' = 'reply_received'"), {"id": contact.id})).one()
    assert created.created_at.date() == labels.day_of("Nov 1", SEEN) and created.created_by_id is None  # the message's own day, credited to nobody
    assert (await db_session.get(ProspectRecord, contact.id, populate_existing=True)).linkedin_status == "follow_up"
    assert (await db_session.execute(text("SELECT status FROM enrollments WHERE contact_id = :id"), {"id": contact.id})).scalar_one() != "active"  # as the events route stops it


async def test_the_same_reply_labelled_today_then_yesterday_is_one_reply(db_session):
    rep, contact = await _setup(db_session)

    await watching.monitor(db_session, rep.user_id, _body(contact.linkedin_url, messages=[_received("Today")]), SEEN)
    await watching.monitor(db_session, rep.user_id, _body(contact.linkedin_url, messages=[_received("Yesterday")], seen=SEEN + timedelta(days=1)), SEEN + timedelta(days=1))

    assert len(await _replies(db_session, contact.id)) == 1


async def test_new_received_alone_records_the_reply_and_with_messages_it_is_the_same_one(db_session):
    rep, contact = await _setup(db_session)
    item = {"text": SECRET, "sent_label": "Today"}

    await watching.monitor(db_session, rep.user_id, _body(contact.linkedin_url, new_received=[item]), SEEN)
    await watching.monitor(db_session, rep.user_id, _body(contact.linkedin_url, messages=[_received("Today")], new_received=[item]), SEEN)
    await watching.monitor(db_session, rep.user_id, _body(contact.linkedin_url, new_received=["a plain string is tolerated"]), SEEN)  # no label: no day, nothing recorded

    assert [words for words, _ in await _replies(db_session, contact.id)] == [SECRET]


async def test_a_learned_address_match_stores_and_an_unmatched_conversation_stores_nothing(db_session):
    rep, contact = await _setup(db_session)
    await suggestions.learn(db_session, rep.user_id, contact.id, person_key(MEMBER), "member_id", SEEN)

    done = await watching.monitor(db_session, rep.user_id, _body(MEMBER, kind="member_id", name="Dana Lee", messages=[_received()]), SEEN)
    stranger = await watching.monitor(db_session, rep.user_id, _body("https://www.linkedin.com/in/cousin", messages=[_received(words="Not for the CRM")]), SEEN)

    assert (done.matched, stranger.dropped) == (1, 1)
    assert [words for words, _ in await _replies(db_session, contact.id)] == [SECRET]
    assert "Not for the CRM" not in "".join((await db_session.execute(text("SELECT content FROM activities WHERE content IS NOT NULL"))).scalars())


async def test_a_match_by_name_alone_stores_no_text_but_the_next_read_by_the_learned_address_does(db_session):
    rep = await rep_actor(db_session)
    first = await _campaign_step(db_session, rep, "Dana")
    contact = await _no_address(db_session, first, address=None)
    await _acme(db_session, contact)
    conversation = {"url": MEMBER, "kind": "member_id", "name": "Dana Lee", "headline": "VP at Acme Payroll", "messages": [_received()]}

    one = await watching.monitor(db_session, rep.user_id, _body(conversation.pop("url"), **conversation), SEEN)

    assert one.matched == 1 and await _replies(db_session, contact.id) == []  # matched by name and company: nothing of what they wrote is kept
    await watching.monitor(db_session, rep.user_id, _body(MEMBER, kind="member_id", name="Dana Lee", headline="VP at Acme Payroll", messages=[_received()]), SEEN)
    assert [words for words, _ in await _replies(db_session, contact.id)] == [SECRET]  # the address is theirs now


async def test_a_by_name_queue_match_stores_nothing(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = utc_now_naive() + timedelta(hours=1)
    mine = {"direction": "sent", "sent_label": "Today", "text": "Hi Dana"}

    done = await watching.monitor(db_session, rep.user_id, _body(MEMBER, kind="member_id", name="Dana Lee", messages=[mine, _received()], seen=now), now)

    assert (done.matched, done.cleared) == (1, 1)  # the rep's own step is settled as before
    assert await _replies(db_session, contact.id) == []


async def test_sent_messages_group_chats_and_direction_less_rows_are_never_replies(db_session):
    rep, contact = await _setup(db_session)
    rows = [{"direction": "sent", "sent_label": "Today", "text": SECRET}, {"direction": None, "sent_label": "Today", "text": "someone in a group"}, {"sent_label": "Today", "text": "no direction at all"}]

    await watching.monitor(db_session, rep.user_id, _body(contact.linkedin_url, messages=rows), SEEN)

    assert await _replies(db_session, contact.id) == []
    assert (await db_session.get(ProspectRecord, contact.id, populate_existing=True)).linkedin_status in (None, "none")


async def test_the_events_route_and_the_messaging_read_count_one_reply_in_either_order(db_session):
    rep, contact = await _setup(db_session)
    other = await _campaign_step(db_session, rep, "Omar")
    omar = await _contact(db_session, other)
    event = lambda person, at: SendEvent(type="reply", linkedin_url=person.linkedin_url, text=SECRET, at=at, external_id=f"ext-{person.id}")  # noqa: E731
    day = SEEN.replace(hour=12).isoformat()

    await watching.monitor(db_session, rep.user_id, _body(contact.linkedin_url, messages=[_received("Today")]), SEEN)
    tally = await events.take_in(db_session, rep.user_id, [event(contact, day)], SEEN)
    await events.take_in(db_session, rep.user_id, [event(omar, day)], SEEN)
    await watching.monitor(db_session, rep.user_id, _body(omar.linkedin_url, messages=[_received("Today")]), SEEN)

    assert tally["duplicates"] == 1
    assert len(await _replies(db_session, contact.id)) == 1 and len(await _replies(db_session, omar.id)) == 1


async def test_the_reply_counts_once_as_a_response_in_analytics_and_not_as_a_touch(db_session):
    rep, contact = await _setup(db_session)
    await watching.monitor(db_session, rep.user_id, _body(contact.linkedin_url, messages=[_received("Today")]), SEEN)
    await watching.monitor(db_session, rep.user_id, _body(contact.linkedin_url, messages=[_received("Today")]), SEEN)

    loaded = await reach.load(db_session, SEEN - timedelta(days=3), SEEN + timedelta(days=3), await load_stages(db_session))

    total = loaded.everyone(list(loaded.by_rep))
    assert contact.id in total.responded and total.linkedin == 0


async def test_the_text_never_reaches_the_intake_log_or_any_log_line(db_session, caplog):
    rep, contact = await _setup(db_session)
    caplog.set_level(logging.DEBUG)

    await watching.monitor(db_session, rep.user_id, _body(contact.linkedin_url, messages=[_received()], new_received=[{"text": SECRET, "sent_label": "Today"}]), SEEN)

    rows = (await db_session.execute(text("SELECT payload::text, verdict_detail FROM linkedin_intake_log"))).all()
    assert rows and not any("Secret pricing" in str(value) for row in rows for value in row)
    payload = (await db_session.execute(text("SELECT payload FROM linkedin_intake_log"))).scalar_one()
    assert payload["new_received"] == 1 and payload["replies_recorded"] == 1  # counts only
    assert "Secret pricing" not in caplog.text and "7731" not in caplog.text
