"""When Watchtower plans to send a LinkedIn step: each row of its queue shows the time (P0, 4 Nov 2026). Open link, which replaced
Send manually on 5 Nov, only copies and opens in the browser, so it has nothing here."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from gtm.modules.linkedin_send import settings as send_settings, views
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, reachable  # noqa: F401  (reachable: outside production the queue only reaches listed addresses)
from tests.gtm.test_gtm_outreach import rep_actor

pytestmark = pytest.mark.usefixtures("verify_off")


async def test_the_planned_time_is_inside_the_reps_working_hours(db_session):
    rep = await rep_actor(db_session)
    limits = await send_settings.load(db_session)
    who = await send_settings.rep_of(db_session, rep.user_id)  # Los Angeles by default, 08:00 to 18:00 on weekdays.
    assert views.planned(limits, who, None, WORKING) == WORKING  # 10:00 there: now.
    evening = datetime(2026, 11, 3, 3, 0)  # 19:00 on Monday there: Tuesday at 08:00.
    assert views.planned(limits, who, None, evening) == datetime(2026, 11, 3, 16, 0)
    assert views.planned(limits, who, WORKING + timedelta(hours=2), WORKING) == WORKING + timedelta(hours=2)  # A retry's own time.
    who.paused_until = WORKING + timedelta(hours=3)  # an old pause left in the column changes nothing
    assert views.planned(limits, who, None, WORKING) == WORKING


async def test_the_card_carries_the_planned_time_while_it_waits(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    sending = (await views.statuses_for(db_session, [draft.id], WORKING))[draft.id]
    assert (sending.chip, sending.planned_at) == ("Waiting", WORKING)
    # Without a clock, as before: no planned time.
    assert (await views.statuses_for(db_session, [draft.id]))[draft.id].planned_at is None
