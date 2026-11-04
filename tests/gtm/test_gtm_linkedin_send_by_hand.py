"""Send manually on a LinkedIn step, and when Watchtower plans to send one (P0, 4 Nov 2026: Watchtower is paused for everyone,
so reps need a way to send from their own LinkedIn without it, and the Watchtower queue shows each row's send time)."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from gtm.modules.linkedin_send import queue, settings as send_settings, views
from gtm.modules.outreach import actions
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, _campaign_step, _item, reachable  # noqa: F401  (reachable: outside production the queue only reaches listed addresses)
from tests.gtm.test_gtm_outreach import email_step, rep_actor

pytestmark = pytest.mark.usefixtures("verify_off")


async def _fresh(session, draft) -> OutreachDraftRecord:
    return await session.get(OutreachDraftRecord, draft.id, populate_existing=True)


async def test_a_draft_is_approved_as_it_stands_and_never_handed_to_watchtower(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await actions.send_linkedin_by_hand(db_session, rep, draft.id, WORKING)
    fresh = await _fresh(db_session, draft)
    assert (fresh.status, fresh.send_note) == ("approved", actions.BY_HAND_NOTE)
    assert await _item(db_session, draft.id) is None
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    # Mark sent finishes it, as for any LinkedIn step the rep sends.
    await actions.mark_sent(db_session, rep, draft.id, WORKING)
    assert (await _fresh(db_session, draft)).status == "sent"


async def test_one_waiting_for_watchtower_comes_off_its_queue(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    assert (await _item(db_session, draft.id)).status == "approved"
    await actions.send_linkedin_by_hand(db_session, rep, draft.id, WORKING)
    assert (await _item(db_session, draft.id)).status == "cancelled"
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    # The card leaves "Waiting for Watchtower" for Approved, where Copy and open and Mark sent are.
    assert draft.id not in await views.statuses_for(db_session, [draft.id], WORKING)


async def test_not_while_watchtower_has_it_in_hand(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    await queue.next_items(db_session, rep.user_id, 10, WORKING)
    with pytest.raises(Unprocessable, match="Watchtower has this one"):
        await actions.send_linkedin_by_hand(db_session, rep, draft.id, WORKING)


async def test_only_a_linkedin_step_with_a_profile_and_the_usual_checks(db_session):
    rep = await rep_actor(db_session)
    email = await _campaign_step(db_session, rep, "Em", steps=[email_step(), email_step(1)], body="Hi")
    with pytest.raises(Unprocessable, match="Only a LinkedIn step"):
        await actions.send_linkedin_by_hand(db_session, rep, email.id, WORKING)
    nobody = await _campaign_step(db_session, rep, "Nolink")
    (await db_session.get(ProspectRecord, nobody.contact_id)).linkedin_url = None
    with pytest.raises(Unprocessable, match="no LinkedIn profile"):
        await actions.send_linkedin_by_hand(db_session, rep, nobody.id, WORKING)
    too_long = await _campaign_step(db_session, rep, "Long", body="x" * 400)
    with pytest.raises(Unprocessable, match="connection note"):
        await actions.send_linkedin_by_hand(db_session, rep, too_long.id, WORKING)
    assert (await _fresh(db_session, too_long)).status == "draft"


async def test_the_planned_time_is_inside_the_reps_working_hours(db_session):
    rep = await rep_actor(db_session)
    limits = await send_settings.load(db_session)
    who = await send_settings.rep_of(db_session, rep.user_id)  # Los Angeles by default, 08:00 to 18:00 on weekdays.
    assert views.planned(limits, who, None, WORKING) == WORKING  # 10:00 there: now.
    evening = datetime(2026, 11, 3, 3, 0)  # 19:00 on Monday there: Tuesday at 08:00.
    assert views.planned(limits, who, None, evening) == datetime(2026, 11, 3, 16, 0)
    assert views.planned(limits, who, WORKING + timedelta(hours=2), WORKING) == WORKING + timedelta(hours=2)  # A retry's own time.
    who.paused_until = WORKING + timedelta(hours=3)
    assert views.planned(limits, who, None, WORKING) == WORKING + timedelta(hours=3)


async def test_the_card_carries_the_planned_time_while_it_waits(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    sending = (await views.statuses_for(db_session, [draft.id], WORKING))[draft.id]
    assert (sending.chip, sending.planned_at) == ("Waiting", WORKING)
    # Without a clock, as before: no planned time.
    assert (await views.statuses_for(db_session, [draft.id]))[draft.id].planned_at is None
