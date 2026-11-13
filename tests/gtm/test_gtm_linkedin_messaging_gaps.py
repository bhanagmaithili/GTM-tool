"""Messaging gaps (12 Nov 2026): an older sent message in the thread settles the open message step, and a matched conversation means connected."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.linkedin_send import watching
from gtm.modules.linkedin_send.read_schemas import MonitorBody, MonitorConversation, MonitorMessage
from gtm.modules.outreach import fit_hold, linkedin_touch
from gtm.modules.outreach.models import ContactLinkedInLinkRecord, OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import RunRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_linkedin_send import reachable  # noqa: F401
from tests.gtm.test_gtm_outreach import email_step, enrolled, message_step, person, rep_actor, sequence_with, company_for
from tests.gtm.test_gtm_watchtower_read_only import _contact, _message_step, _status

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("verify_off")]


def _now():
    return utc_now_naive() + timedelta(hours=1)


def _talk(contact, now, label, **more):
    return MonitorBody(conversations=[MonitorConversation(person_url=contact.linkedin_url, person_name="Dana", observed_at=now.isoformat(), messages=[MonitorMessage(direction="sent", sent_label=label, text="Hello there")], **more)])


async def _touches(session, contact_id) -> int:
    return await session.scalar(text("SELECT count(*) FROM activities WHERE contact_id = :c AND type = 'linkedin'"), {"c": contact_id})


async def test_an_old_sent_message_on_or_after_the_step_settles_it_and_counts_once(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    result = await watching.monitor(db_session, rep.user_id, _talk(contact, now, "Today"), now)
    assert result.cleared == 1 and await _status(db_session, draft.id) == "sent"
    assert await _touches(db_session, contact.id) == 1  # the step's own touch; the backfilled one for the same message adds none
    await watching.monitor(db_session, rep.user_id, _talk(contact, now, "Today"), now)
    assert await _touches(db_session, contact.id) == 1


async def test_a_message_from_before_the_step_or_with_no_day_does_not_settle(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    assert (await watching.monitor(db_session, rep.user_id, _talk(contact, now, "3 days ago"), now)).cleared == 0
    assert (await watching.monitor(db_session, rep.user_id, _talk(contact, now, None), now)).cleared == 0
    assert await _status(db_session, draft.id) == "draft"


async def test_a_held_step_stays_held(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    contact.prospect_status = fit_hold.REJECTED
    await db_session.flush()
    now = _now()
    assert (await watching.monitor(db_session, rep.user_id, _talk(contact, now, "Today"), now)).cleared == 0
    assert await _status(db_session, draft.id) != "sent"


async def test_a_name_with_no_message_sent_since_the_step_does_not_settle_by_the_thread(db_session):
    rep = await rep_actor(db_session)
    draft = await _message_step(db_session, rep, "Dana")
    contact = await _contact(db_session, draft)
    now = _now()
    body = MonitorBody(conversations=[MonitorConversation(person_url="https://www.linkedin.com/in/ACoAAxxxxxxxxxxxxxx", person_url_kind="member_id", person_name=f"{contact.first_name} {contact.last_name}", observed_at=now.isoformat(), messages=[MonitorMessage(direction="sent", sent_label="3 days ago", text="Hi")])])
    assert (await watching.monitor(db_session, rep.user_id, body, now)).cleared == 0  # the new narrow rule (tests/gtm/test_gtm_linkedin_by_name_queue.py): a name settles only with a message sent since the step
    assert await _status(db_session, draft.id) == "draft"


async def _waiting(session, rep, name="Dana", dnc=False):
    company = await company_for(session, rep, name=f"{name}Co")
    contact = await person(session, rep, company, name, linkedin_url="https://www.linkedin.com/in/dana-gap")
    await linkedin_touch.set_link(session, contact, rep.user_id, "pending", utc_now_naive())
    sequence = await sequence_with(session, rep, [message_step(), message_step(1), email_step(1)], name="Gap campaign")
    enrollment = await enrolled(session, rep, sequence, contact)
    if dnc:
        (await session.get(ProspectRecord, contact)).do_not_contact = True
        await session.flush()
    return contact, enrollment


async def _runs(session, enrollment):
    return (await session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id).order_by(RunRecord.step_number).execution_options(populate_existing=True))).all()


async def _drafts(session, contact) -> int:
    return len((await session.scalars(select(OutreachDraftRecord).where(OutreachDraftRecord.contact_id == contact, OutreachDraftRecord.channel == "linkedin_message").execution_options(populate_existing=True))).all())


async def test_a_matched_conversation_brings_back_the_message_waiting_for_acceptance_once(db_session):
    rep = await rep_actor(db_session)
    contact, enrollment = await _waiting(db_session, rep)
    prospect = await db_session.get(ProspectRecord, contact)
    now = _now()
    read = MonitorBody(conversations=[MonitorConversation(person_url=prospect.linkedin_url, person_name="Dana", observed_at=now.isoformat(), messages=[MonitorMessage(direction="sent", sent_label="Today", text="Hi!")])])
    await watching.monitor(db_session, rep.user_id, read, now)
    first = (await _runs(db_session, enrollment))[0]
    assert (first.status, first.outcome) == ("waiting", None) and await _drafts(db_session, contact) == 1
    link = await db_session.scalar(select(ContactLinkedInLinkRecord.status).where(ContactLinkedInLinkRecord.contact_id == contact, ContactLinkedInLinkRecord.user_id == rep.user_id).execution_options(populate_existing=True))
    assert link in ("connected", "replied")
    await watching._connected_by_thread(db_session, prospect, rep.user_id, now, now)  # a second read: nothing more is brought back, the next message waits for its own turn
    assert (await _runs(db_session, enrollment))[1].outcome == "waiting_accept" and await _drafts(db_session, contact) == 1
    assert await _touches(db_session, contact) <= 1  # a reply may be logged as history; no connect is counted
    assert await db_session.scalar(text("SELECT count(*) FROM activities WHERE contact_id = :c AND metadata->>'event' = 'linkedin_connect'"), {"c": contact}) == 0


async def test_a_do_not_contact_person_changes_nothing(db_session):
    rep = await rep_actor(db_session)
    contact, enrollment = await _waiting(db_session, rep, dnc=True)
    prospect = await db_session.get(ProspectRecord, contact)
    now = _now()
    await watching.monitor(db_session, rep.user_id, MonitorBody(conversations=[MonitorConversation(person_url=prospect.linkedin_url, person_name="Dana", observed_at=now.isoformat(), messages=[MonitorMessage(direction="sent", sent_label="Today", text="Hi")])]), now)
    assert (await _runs(db_session, enrollment))[0].outcome == "waiting_accept" and await _drafts(db_session, contact) == 0
