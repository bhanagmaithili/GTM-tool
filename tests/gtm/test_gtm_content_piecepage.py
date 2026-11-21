"""Phase 1 track F: the piece page's door. Closed by default; open only for a channel on the new flow and for Raghav's role or named people; marketing only."""
from __future__ import annotations

from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_publish_page import _on, _setup

URL = "/api/v2/content-publish"


async def test_closed_by_default_then_open_for_named_people(api, db_session):
    s = await _setup(api, db_session)
    door = f"{URL}/{s['pid']}/page"
    assert (await api.get(door, headers=s["harikas"])).json() == {"open": False}
    assert (await api.get(door, headers=s["raghavs"])).json() == {"open": False}  # no channel is on yet
    await _on(api, s, db=db_session)
    assert (await api.get(door, headers=s["harikas"])).json() == {"open": True}
    assert (await api.get(door, headers=s["raghavs"])).json() == {"open": True}
    assert (await api.get(door, headers=s["admins"])).json() == {"open": True}


async def test_not_named_or_not_marketing_stays_closed(api, db_session):
    s = await _setup(api, db_session)
    await _on(api, s, db=db_session)
    door = f"{URL}/{s['pid']}/page"
    assert (await api.get(door, headers=s["others"])).json() == {"open": False}  # marketing, not named

    ae = await make_user(db_session, role="ae")
    assert (await api.get(door, headers=bearer(token_for(ae, "ae"))) ).status_code == 403


async def test_a_channel_that_is_off_stays_closed(api, db_session):
    s = await _setup(api, db_session, channel="Newsletter")
    await _on(api, s, channel="LinkedIn company page", db=db_session)  # a different channel is on
    assert (await api.get(f"{URL}/{s['pid']}/page", headers=s["harikas"])).json() == {"open": False}
