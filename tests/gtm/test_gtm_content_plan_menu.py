"""The Marketing side menu layout (spec section 1): everyone who has the Marketing menu gets the new layout, the CEO included; each entry follows the person's own rights. Read only."""
from __future__ import annotations

from tests.gtm.test_gtm_content_plan_research import BASE, _name, _person, _team


async def test_everyone_with_the_marketing_menu_gets_the_new_layout_and_each_entry_follows_their_rights(api, db_session):
    raghav, ceo, vinay, harika, other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    mahesh = await _person(db_session, "ae")
    sdr = await _person(db_session, "sdr")
    head = await _person(db_session, "marketing_head")  # a marketing head without the grant
    get = lambda who: api.get(f"{BASE}/menu", headers=who[1])  # noqa: E731
    assert (await get(raghav)).json() == {"new_menu": True, "content": ["plan", "research", "publish"], "workflows": True}
    assert (await get(ceo)).json() == {"new_menu": True, "content": ["plan", "research", "publish"], "workflows": True}  # the CEO now sees the new layout, with Workflows by role
    assert (await get(harika)).json() == {"new_menu": True, "content": ["plan", "publish"], "workflows": False}
    assert (await get(vinay)).json() == {"new_menu": True, "content": ["research"], "workflows": False}
    for who in (other, head):  # on the Marketing menu, but with no Content page to open: the Content group is left out
        assert (await get(who)).json() == {"new_menu": True, "content": [], "workflows": False}
    got = await get(mahesh)  # a rep has no Marketing menu: unchanged
    assert got.status_code == 403 or got.json()["new_menu"] is False
    got = await get(sdr)
    assert got.status_code == 403 or got.json()["new_menu"] is False
    assert (await api.get(f"{BASE}/menu")).status_code in (401, 403)
