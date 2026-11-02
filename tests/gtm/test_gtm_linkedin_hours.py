"""Hours follow the zone a rep works in: an admin's choice first, then their browser's, and any time if they chose that in Watchtower."""
from __future__ import annotations

from datetime import datetime

import pytest

from gtm.modules.linkedin_send import queue, settings as send_settings, views
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_outreach import rep_actor

# A Tuesday, 03:30 in California and 17:00 in India.
INDIA_AFTERNOON = datetime(2026, 11, 3, 11, 30)


@pytest.fixture(autouse=True)
def reachable(monkeypatch):
    monkeypatch.setattr(queue, "may_reach", lambda address: True)


async def _limits_and_rep(session, rep):
    return await send_settings.load(session), await send_settings.rep_of(session, rep.user_id)


async def test_an_admins_zone_wins_over_the_browsers_and_can_be_cleared(db_session):
    rep = await rep_actor(db_session)
    await views.config_for(db_session, rep.user_id, "America/Los_Angeles", None, INDIA_AFTERNOON)
    limits, row = await _limits_and_rep(db_session, rep)
    assert send_settings.in_hours(limits, row, INDIA_AFTERNOON) is False

    await views.save_rep(db_session, rep.user_id, None, None, INDIA_AFTERNOON, timezone_set="Asia/Kolkata", sets_zone=True)
    limits, row = await _limits_and_rep(db_session, rep)
    assert send_settings.in_hours(limits, row, INDIA_AFTERNOON) is True
    config = await views.config_for(db_session, rep.user_id, "America/Los_Angeles", None, INDIA_AFTERNOON)
    assert config.hours.timezone == "Asia/Kolkata"

    await views.save_rep(db_session, rep.user_id, None, None, INDIA_AFTERNOON)  # Not sent, so it stays.
    assert (await send_settings.rep_of(db_session, rep.user_id)).timezone_set == "Asia/Kolkata"
    await views.save_rep(db_session, rep.user_id, None, None, INDIA_AFTERNOON, timezone_set=None, sets_zone=True)
    limits, row = await _limits_and_rep(db_session, rep)
    assert row.timezone_set is None and send_settings.in_hours(limits, row, INDIA_AFTERNOON) is False


async def test_a_made_up_zone_is_refused(db_session):
    rep = await rep_actor(db_session)
    with pytest.raises(Unprocessable):
        await views.save_rep(db_session, rep.user_id, None, None, INDIA_AFTERNOON, timezone_set="Mars/Olympus", sets_zone=True)


async def test_any_time_in_watchtower_isnt_held_by_hours_and_can_be_undone(db_session):
    rep = await rep_actor(db_session)
    config = await views.config_for(db_session, rep.user_id, "America/Los_Angeles", None, INDIA_AFTERNOON, hours="any")
    assert config.hours.any_time is True
    limits, row = await _limits_and_rep(db_session, rep)
    assert send_settings.in_hours(limits, row, INDIA_AFTERNOON) is True
    config = await views.config_for(db_session, rep.user_id, "America/Los_Angeles", None, INDIA_AFTERNOON)
    assert config.hours.any_time is False
    limits, row = await _limits_and_rep(db_session, rep)
    assert send_settings.in_hours(limits, row, INDIA_AFTERNOON) is False


async def test_only_someone_who_sets_up_sending_can_change_a_reps_zone(api, db_session):
    rep = await rep_actor(db_session)
    other = await make_user(db_session, role="sdr", email="sam@beacon.li")
    refused = await api.patch(f"/api/v2/linkedin-send/people/{rep.user_id}", json={"timezone_set": "Asia/Kolkata"}, headers=bearer(token_for(other, "sdr")))
    assert refused.status_code == 403
