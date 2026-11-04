"""Mark sent on a connection request, checked by Watchtower (interim, 3 Nov 2026: Mahesh had already sent a connection note
the CRM still wanted him to review and send, and only Skip was offered, which records it as not done)."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text

from gtm.modules.linkedin_send import queue, views
from gtm.modules.linkedin_send.vocabulary import CONFIRMED_EARLIER, MARKED_NOTE, NOT_FOUND_NOTE
from gtm.modules.outreach import actions
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.sequences.models import RunRecord
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from tests.gtm.test_gtm_linkedin_send import WORKING, _campaign_step, _item, reachable  # noqa: F401  (reachable: outside production the queue only reaches listed addresses)
from tests.gtm.test_gtm_outreach import connect_step, email_step, message_step, rep_actor

pytestmark = pytest.mark.usefixtures("verify_off")  # The interim Mark sent, before Watchtower checked it (267).


async def _marked(session, rep, name="Dana"):
    draft = await _campaign_step(session, rep, name)
    await actions.mark_connect_sent(session, rep, draft.id, WORKING)
    return draft, await _item(session, draft.id)


async def _logged(session, contact_id) -> list[str]:
    return list((await session.execute(text("SELECT content FROM activities WHERE contact_id = :id AND type = 'linkedin' ORDER BY created_at"), {"id": contact_id})).scalars())


async def test_mark_sent_approves_the_card_and_queues_it_for_watchtower_to_check(db_session):
    rep = await rep_actor(db_session)
    draft, item = await _marked(db_session, rep)
    fresh = await db_session.get(OutreachDraftRecord, draft.id, populate_existing=True)
    assert fresh.status == "approved" and fresh.send_note == MARKED_NOTE
    assert item is not None and item.marked_by_rep and item.kind == "connect" and item.text == "Hi Dana, let's connect."


@pytest.mark.parametrize(("status", "detail"), [("sent", "Invitation already pending"), ("already_connected", None)])
async def test_an_invitation_or_connection_already_there_makes_the_step_done(db_session, status, detail):
    rep = await rep_actor(db_session)
    draft, item = await _marked(db_session, rep)
    picked = (await queue.next_items(db_session, rep.user_id, 10, WORKING))[0]["item_id"]
    assert str(picked) == str(item.id)
    await queue.acknowledge(db_session, rep.user_id, item.id, status, detail, WORKING, None, WORKING)
    fresh = await db_session.get(OutreachDraftRecord, draft.id, populate_existing=True)
    run = await db_session.get(RunRecord, fresh.run_id, populate_existing=True)
    assert fresh.status == "sent" and run.status == "done" and run.outcome == "sent"  # Done, not skipped: the campaign moves on.
    assert await _logged(db_session, draft.contact_id) == [CONFIRMED_EARLIER]  # Never the drafted words.


async def test_none_there_means_watchtower_sent_it_now_and_it_counts(db_session):
    rep = await rep_actor(db_session)
    draft, item = await _marked(db_session, rep)
    await queue.next_items(db_session, rep.user_id, 10, WORKING)
    await queue.acknowledge(db_session, rep.user_id, item.id, "sent", None, WORKING, None, WORKING)
    fresh = await db_session.get(OutreachDraftRecord, draft.id, populate_existing=True)
    assert fresh.status == "sent" and fresh.send_note == NOT_FOUND_NOTE
    [logged] = await _logged(db_session, draft.contact_id)
    assert logged.startswith("Hi Dana, let's connect.") and logged.endswith(NOT_FOUND_NOTE)
    overview = await views.overview(db_session, can_edit=True, now=WORKING)
    assert next(person for person in overview.people if person.user.id == rep.user_id).marked_not_found_week == 1  # For admins.


async def test_any_other_result_comes_back_to_the_rep_as_today(db_session):
    rep = await rep_actor(db_session)
    draft, item = await _marked(db_session, rep)
    await queue.next_items(db_session, rep.user_id, 10, WORKING)
    await queue.acknowledge(db_session, rep.user_id, item.id, "profile_not_found", "No such profile", None, None, WORKING)
    fresh = await db_session.get(OutreachDraftRecord, draft.id, populate_existing=True)
    assert fresh.status != "sent" and fresh.delivery_state == "needs_you"


async def test_only_a_connection_request_is_marked_sent_this_way(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Mo", steps=[message_step(), email_step(1)], body="Thanks for connecting.")
    with pytest.raises(Unprocessable, match="Only a connection request"):
        await actions.mark_connect_sent(db_session, rep, draft.id, WORKING)
    assert await _item(db_session, draft.id) is None


async def test_another_rep_cant(db_session):
    rep, other = await rep_actor(db_session), await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep, "Kai", steps=[connect_step(), email_step(1)])
    with pytest.raises((Forbidden, NotFound)):
        await actions.mark_connect_sent(db_session, other, draft.id, WORKING)
    assert (await db_session.scalars(select(OutreachDraftRecord.status).where(OutreachDraftRecord.id == draft.id))).one() == "draft"
