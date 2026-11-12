"""A campaign's email goes from an inbox of the person running it (Rakesh, 12 Nov). "The inbox they've already heard from" used to be any
rep's: a contact Mahesh's inbox had emailed kept going from Mahesh's inbox while the campaign, its tasks and nudges were Sandeep's."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from gtm.modules.outreach import own_mailbox, sender
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import EnrollmentRecord
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_outreach_sending import FakeGmail, approved, fresh, moment, new_step, reachable, reply_step, scene, sessions_of, tick, workspace_in_utc  # noqa: F401

_d = OutreachDraftRecord
_i = OutreachInboxRecord


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


async def handed_over(session, gmail: FakeGmail):
    """Mahesh's inbox sends the first email, then the person and their campaign go to Sandeep."""
    mahesh = await rep_actor(session, inboxes=1)
    sandeep = await rep_actor(session, inboxes=1)
    mahesh, contact, enrollment = await scene(session, [new_step(), reply_step()], rep=mahesh)
    first = await approved(session, mahesh, contact, moment())
    await tick(session, gmail, moment())
    await fresh(session, first)
    assert first.status == "sent"
    assert await engine.follow_owner_change(session, contact, sandeep.user_id, mahesh.user_id) == 1
    await session.commit()
    return mahesh, sandeep, contact, enrollment, first


async def test_the_inbox_they_heard_from_counts_only_when_it_is_the_senders_own(db_session, gmail):
    mahesh, sandeep, contact, _, first = await handed_over(db_session, gmail)
    assert await sender.sticky_inbox(db_session, contact, mahesh.user_id) == first.outreach_inbox_id
    assert await sender.sticky_inbox(db_session, contact, sandeep.user_id) is None


async def test_after_a_hand_over_the_follow_up_goes_from_the_new_senders_inbox_as_a_new_message_that_reads_as_a_reply(db_session, gmail):
    mahesh, sandeep, contact, enrollment, first = await handed_over(db_session, gmail)
    theirs = await db_session.scalar(select(_i).where(_i.user_id == sandeep.user_id))
    second = await approved(db_session, sandeep, contact, moment(days=1), body="Following up, Dana", subject=None)
    second.thread = "reply"
    await db_session.commit()
    # The card already names Sandeep's inbox.
    route = (await own_mailbox.routes_for(db_session, [(second, await db_session.get(EnrollmentRecord, enrollment.id))], moment(days=1)))[second.id]
    assert route.inbox_id == theirs.id
    await tick(db_session, gmail, moment(days=1))
    await fresh(db_session, second)
    assert second.status == "sent" and second.outreach_inbox_id == theirs.id
    went = gmail.sent[1]
    assert went["thread_id"] is None and went["message"]["Subject"] == "Re: Quick question" and went["message"]["In-Reply-To"] == first.rfc_message_id
    # And from then on Sandeep's inbox is the one they've heard from, for Sandeep.
    assert await sender.sticky_inbox(db_session, contact, sandeep.user_id) == theirs.id
