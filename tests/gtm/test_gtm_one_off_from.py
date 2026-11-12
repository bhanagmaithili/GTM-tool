"""Choosing the From on an email written on a prospect's page (Rakesh, 12 Nov): the rep's own mailbox stays the default, and their own
outreach inboxes and aliases that can send today are offered. A one-off counts against that inbox's day, never goes to someone on a
live deal from an outreach inbox, and a reply to it is read as a reply to a campaign email is."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text

from gtm.integrations.gmail import GmailError
from gtm.modules.outreach import inbox_limits, one_off
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_outreach import company_for, make_inbox, person, rep_actor
from tests.gtm.test_gtm_outreach_sending import FakeGmail, moment, reachable, read_mail, sessions_of, workspace_in_utc  # noqa: F401
from tests.gtm.factories import make_deal

_i = OutreachInboxRecord


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


async def rep_and_person(session, inboxes: int = 1):
    rep = await rep_actor(session, inboxes=inboxes)
    company = await company_for(session, rep)
    contact = await person(session, rep, company, "Dana")
    mine = (await session.scalars(select(_i).where(_i.user_id == rep.user_id).order_by(_i.email))).all()
    return rep, company, contact, mine


async def activity(session, contact):
    return (await session.execute(text("select source, email_from, email_to, email_subject, content, metadata from activities where contact_id = :c and type = 'email' order by created_at"), {"c": contact})).all()


async def test_the_reps_own_identities_that_can_send_today_are_offered_with_what_each_has_left(db_session):
    rep, _, contact, (first, second) = await rep_and_person(db_session, inboxes=2)
    other = await rep_actor(db_session, inboxes=1)  # another rep's inbox is never offered
    warming = await make_inbox(db_session, rep, "ada.warm@trybeacon.co", status="warming", started=moment())
    paused = await make_inbox(db_session, rep, "ada.paused@trybeacon.co", status="paused")
    conf = outreach_settings(await engine.settings(db_session))
    first.sent_today, first.counted_on = inbox_limits.cap_today(first, conf, moment()), inbox_limits.today_of(conf, moment())
    await db_session.flush()
    found = await one_off.options(db_session, rep, contact, moment())
    assert found.own_only is None and [choice.email for choice in found.choices] == [first.email, second.email]
    assert {warming.email, paused.email}.isdisjoint(choice.email for choice in found.choices) and other.user_id != rep.user_id
    used, free = found.choices
    assert (used.usable, used.left_today, used.reason) == (False, 0, one_off.USED_UP)
    assert free.usable and free.left_today == inbox_limits.cap_today(second, conf, moment()) and free.kind == "mailbox"


async def test_a_one_off_goes_from_the_chosen_inbox_at_once_counts_on_its_day_and_lands_on_the_timeline(db_session, gmail):
    rep, _, contact, (inbox,) = await rep_and_person(db_session)
    inbox.signature = "Ada Rep\nBeacon"
    address = (await db_session.get(ProspectRecord, contact)).email
    before = (await one_off.options(db_session, rep, contact, moment())).choices[0].left_today
    sent = await one_off.send(db_session, rep, gmail, one_off.OneOffSend(inbox_id=inbox.id, contact_id=contact, subject="Quick question", body="Hello Dana"), moment())
    went = gmail.sent[0]
    assert went["message"]["From"] == f"Ada Rep <{inbox.email}>" and went["message"]["To"] == address and went["message"]["Subject"] == "Quick question"
    assert went["text"].strip() == "Hello Dana\n\nAda Rep\nBeacon" and went["thread_id"] is None
    await db_session.refresh(inbox)
    assert (inbox.sent_today, inbox.sent_today_manual) == (0, 1) and sent.left_today == before - 1 and sent.from_email == inbox.email
    assert inbox.next_send_at > moment()  # the next campaign email keeps its gap after it
    (row,) = await activity(db_session, contact)
    assert (row.source, row.email_from, row.email_to, row.email_subject) == ("manual", inbox.email, address, "Quick question")
    assert row.metadata["event"] == one_off.EVENT and row.metadata["inbox_id"] == str(inbox.id) and row.metadata["gmail_id"] == "g1"


async def test_reading_the_inbox_does_not_count_the_one_off_twice_and_takes_in_the_reply(db_session, gmail):
    rep, _, contact, (inbox,) = await rep_and_person(db_session)
    address = (await db_session.get(ProspectRecord, contact)).email
    await one_off.send(db_session, rep, gmail, one_off.OneOffSend(inbox_id=inbox.id, contact_id=contact, subject="Quick question", body="Hello Dana"), moment())
    gmail.arrives("g1", labels=("SENT",), thread_id="t1", to=f"Dana <{address}>", from_=f"Ada <{inbox.email}>", subject="Quick question", text_body="Hello Dana")
    gmail.arrives("r1", thread_id="t1", from_=f"Dana Lee <{address}>", to=inbox.email, subject="Re: Quick question", message_id="<r1@acme.example>", text_body="Yes, let's talk.")
    await read_mail(db_session, gmail, moment(hour=15))
    await db_session.refresh(inbox)
    assert inbox.sent_today_manual == 1
    rows = await activity(db_session, contact)
    assert len(rows) == 2 and rows[1].metadata.get("event") == "reply_received" and "let's talk" in rows[1].content


async def test_a_stranger_writing_to_the_inbox_is_still_left_alone(db_session, gmail):
    rep, _, contact, (inbox,) = await rep_and_person(db_session)
    address = (await db_session.get(ProspectRecord, contact)).email
    gmail.arrives("r1", thread_id="t9", from_=f"Dana Lee <{address}>", to=inbox.email, subject="Hello", message_id="<r9@acme.example>", text_body="Unprompted.")
    await read_mail(db_session, gmail, moment(hour=15))
    assert await activity(db_session, contact) == []


async def test_what_stops_a_one_off_from_an_outreach_inbox(db_session, gmail):
    rep, company, contact, (inbox,) = await rep_and_person(db_session)
    other = await rep_actor(db_session, inboxes=1)
    theirs = await db_session.scalar(select(_i).where(_i.user_id == other.user_id))
    ask = lambda inbox_id, who=contact: one_off.OneOffSend(inbox_id=inbox_id, contact_id=who, subject="Hi", body="Hello")  # noqa: E731
    with pytest.raises(Unprocessable, match="isn't one of your outreach inboxes"):
        await one_off.send(db_session, rep, gmail, ask(theirs.id), moment())
    conf = outreach_settings(await engine.settings(db_session))
    inbox.sent_today, inbox.counted_on = inbox_limits.cap_today(inbox, conf, moment()), inbox_limits.today_of(conf, moment())
    await db_session.flush()
    with pytest.raises(Unprocessable, match="limit on this inbox is used up"):
        await one_off.send(db_session, rep, gmail, ask(inbox.id), moment())
    inbox.sent_today = 0
    bounced = await person(db_session, rep, company, "Bo", email_status="bounced")
    with pytest.raises(Unprocessable, match="can't be sent to from an outreach inbox"):
        await one_off.send(db_session, rep, gmail, ask(inbox.id, bounced), moment())
    assert (await one_off.options(db_session, rep, bounced, moment())).own_only == one_off.CANT_BE_EMAILED
    inbox.status = "paused"
    await db_session.flush()
    with pytest.raises(Unprocessable, match="can't send today"):
        await one_off.send(db_session, rep, gmail, ask(inbox.id), moment())
    assert gmail.sent == []


async def test_someone_on_a_live_deal_only_hears_from_the_reps_own_mailbox(db_session, gmail):
    rep, company, contact, (inbox,) = await rep_and_person(db_session)
    await make_deal(db_session, company, name="Acme deal", stage="demo_done")
    found = await one_off.options(db_session, rep, contact, moment())
    assert found.own_only == one_off.LIVE_DEAL and found.choices == []
    with pytest.raises(Unprocessable, match="live deal"):
        await one_off.send(db_session, rep, gmail, one_off.OneOffSend(inbox_id=inbox.id, contact_id=contact, subject="Hi", body="Hello"), moment())
    assert gmail.sent == []


async def test_gmail_refusing_it_counts_nothing(db_session, gmail):
    rep, _, contact, (inbox,) = await rep_and_person(db_session)
    gmail.fail_send = GmailError("Gmail is busy.")
    with pytest.raises(Unprocessable, match="Not sent: Gmail is busy."):
        await one_off.send(db_session, rep, gmail, one_off.OneOffSend(inbox_id=inbox.id, contact_id=contact, subject="Hi", body="Hello"), moment())
    await db_session.refresh(inbox)
    assert inbox.sent_today_manual == 0 and await activity(db_session, contact) == []
