"""Already connected (12 Nov 2026): Watchtower saw the person is a 1st-degree connection, so the connect step is done, with no invitation counted for the rep."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.linkedin_send import loop, tags
from gtm.modules.linkedin_send.loop_schemas import ExpectationSeen
from gtm.modules.linkedin_send.models import LinkedInSeenRecord
from gtm.modules.linkedin_send.models_loop import LinkedInExpectationRecord as _E
from gtm.modules.outreach import fit_hold, linkedin_touch
from gtm.modules.outreach.models import ContactLinkedInLinkRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import RunRecord
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, _campaign_step, reachable  # noqa: F401
from tests.gtm.test_gtm_linkedin_verify_mark_sent import _fresh
from tests.gtm.test_gtm_outreach import connect_step, email_step, message_step, rep_actor

pytestmark = pytest.mark.asyncio
NOW = WORKING
AT = (WORKING - timedelta(minutes=10)).isoformat()


def _seen(source="already_connected") -> ExpectationSeen:
    return ExpectationSeen(observed_at=AT, source=source)


async def _connects(session, contact_id) -> int:
    return await session.scalar(text("SELECT count(*) FROM activities WHERE contact_id = :c AND metadata->>'event' = 'linkedin_connect'"), {"c": contact_id})


async def _scene(session, rep, name="Dana", steps=None):
    draft = await _approved(session, rep, name, steps=steps or [connect_step(), message_step(1), email_step(1)])
    return draft, await loop.create(session, rep.user_id, draft.id, NOW)


async def _link(session, rep, contact_id):
    link = ContactLinkedInLinkRecord
    return await session.scalar(select(link.status).where(link.contact_id == contact_id, link.user_id == rep.user_id).execution_options(populate_existing=True))


async def test_already_connected_confirms_the_connect_without_counting_one_and_brings_the_message_back(db_session):
    rep = await rep_actor(db_session)
    draft, made = await _scene(db_session, rep)
    ack = await loop.observed(db_session, rep.user_id, made.id, _seen(), NOW)
    assert (ack.confirmed, ack.status, ack.draft_id) == (True, "confirmed", draft.id)
    draft = await _fresh(db_session, draft.id)
    assert draft.status == "sent" and draft.linkedin_confirmed_at is not None and draft.delivery_state == "done_by_hand"
    row = await db_session.get(_E, made.id, populate_existing=True)
    assert (row.status, row.observed_source) == ("confirmed", "already_connected")
    assert await _connects(db_session, draft.contact_id) == 0
    assert await _link(db_session, rep, draft.contact_id) == "connected"
    kept = await db_session.scalar(select(LinkedInSeenRecord).where(LinkedInSeenRecord.contact_id == draft.contact_id, LinkedInSeenRecord.rep_user_id == rep.user_id))
    assert kept is not None and kept.kind == "connected"
    messages = (await db_session.scalars(select(RunRecord).where(RunRecord.enrollment_id == draft.enrollment_id, RunRecord.step_number > 0).execution_options(populate_existing=True))).all()
    assert any(run.kind == "linkedin" and run.outcome != "waiting_accept" and run.status == "waiting" for run in messages)
    tag = (await tags.for_drafts(db_session, [draft]))[draft.id]
    assert tag.state == "confirmed" and tag.at is not None and tag.why == "Already connected on LinkedIn: no invitation was sent from the CRM"


async def test_a_connect_touch_already_on_file_is_reused_and_still_one(db_session):
    rep = await rep_actor(db_session)
    draft, made = await _scene(db_session, rep)
    await linkedin_touch.log(db_session, draft.contact_id, rep.user_id, "x", {"event": "linkedin_connect"}, WORKING - timedelta(days=2))
    assert await _connects(db_session, draft.contact_id) == 1
    assert (await loop.observed(db_session, rep.user_id, made.id, _seen("already_connected_sales_nav"), NOW)).status == "confirmed"
    assert await _connects(db_session, draft.contact_id) == 1
    assert (await db_session.get(_E, made.id, populate_existing=True)).observed_source == "already_connected"  # the Sales Navigator variant is stored the same way
    assert (await _fresh(db_session, draft.id)).linkedin_confirmed_at is not None


async def test_a_held_step_stays_held(db_session):
    rep = await rep_actor(db_session)
    draft, made = await _scene(db_session, rep)
    contact = await db_session.get(ProspectRecord, draft.contact_id)
    contact.prospect_status = fit_hold.REJECTED
    await db_session.flush()
    with pytest.raises(loop.Refused) as refused:
        await loop.observed(db_session, rep.user_id, made.id, _seen(), NOW)
    assert (refused.value.status, refused.value.code) == (409, "held")
    assert (await _fresh(db_session, draft.id)).linkedin_confirmed_at is None and await _link(db_session, rep, draft.contact_id) is None


async def test_a_message_expectation_is_refused_and_nothing_is_confirmed(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep, "Mo")
    draft.channel = "linkedin_message"
    await db_session.flush()
    made = await loop.create(db_session, rep.user_id, draft.id, NOW)
    with pytest.raises(loop.Refused) as refused:
        await loop.observed(db_session, rep.user_id, made.id, _seen(), NOW)
    assert (refused.value.status, refused.value.code) == (422, "not_connect")
    assert (await _fresh(db_session, draft.id)).linkedin_confirmed_at is None
    assert (await db_session.get(_E, made.id, populate_existing=True)).status == "sent"


async def test_another_rep_gets_404_and_a_second_call_answers_already(db_session):
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    draft, made = await _scene(db_session, rep)
    with pytest.raises(loop.Refused) as refused:
        await loop.observed(db_session, other.user_id, made.id, _seen(), NOW)
    assert (refused.value.status, refused.value.code) == (404, "unknown_expectation")
    await loop.observed(db_session, rep.user_id, made.id, _seen(), NOW)
    again = await loop.observed(db_session, rep.user_id, made.id, _seen(), NOW + timedelta(minutes=1))
    assert (again.confirmed, again.status) == (True, "already")
    assert await _connects(db_session, draft.contact_id) == 0


async def test_other_sources_are_untouched_and_carry_no_why(db_session):
    rep = await rep_actor(db_session)
    draft, made = await _scene(db_session, rep)
    await loop.observed(db_session, rep.user_id, made.id, _seen("profile_flip"), NOW)
    draft = await _fresh(db_session, draft.id)
    assert await _connects(db_session, draft.contact_id) == 1
    assert (await tags.for_drafts(db_session, [draft]))[draft.id].why is None
