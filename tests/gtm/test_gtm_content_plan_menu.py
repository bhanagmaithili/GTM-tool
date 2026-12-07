"""The Marketing side menu layout (spec section 1): everyone who has the Marketing menu gets the new layout, the CEO included; each entry follows the person's own rights. Read only."""
from __future__ import annotations

from tests.gtm.test_gtm_content_plan_research import BASE, _name, _person, _team

READ = ["overview", "campaigns", "lead_scoring", "data_health", "budget"]  # the Demand gen pages everyone on the Marketing menu may open


async def test_everyone_with_the_marketing_menu_gets_the_new_layout_and_each_entry_follows_their_rights(api, db_session):
    raghav, ceo, vinay, harika, other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    mahesh = await _person(db_session, "ae")
    sdr = await _person(db_session, "sdr")
    head = await _person(db_session, "marketing_head")  # a marketing head without the grant
    get = lambda who: api.get(f"{BASE}/menu", headers=who[1])  # noqa: E731
    assert (await get(raghav)).json() == {"new_menu": True, "content": ["plan", "research", "publish"], "workflows": True, "demand_gen": [*READ, "send"]}
    assert (await get(ceo)).json() == {"new_menu": True, "content": ["plan", "research", "publish"], "workflows": True, "demand_gen": [*READ, "send"]}  # the CEO now sees the new layout, with Workflows by role
    for who in (harika, vinay, other, head):  # anyone on the Marketing menu may OPEN every Content page (read only); Workflows is for admins only
        assert (await get(who)).json() == {"new_menu": True, "content": ["plan", "research", "publish"], "workflows": False, "demand_gen": READ}  # read pages only: Send to platforms is for admins and the people named to send
    got = await get(mahesh)  # a rep has no Marketing menu: unchanged
    assert got.status_code == 403 or got.json()["new_menu"] is False
    got = await get(sdr)
    assert got.status_code == 403 or got.json()["new_menu"] is False
    assert (await api.get(f"{BASE}/menu")).status_code in (401, 403)


async def test_the_people_named_to_send_see_send_to_platforms_and_nobody_else_does(api, db_session):
    raghav, _ceo, vinay, harika, _ = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    assert "send" not in (await api.get(f"{BASE}/menu", headers=vinay[1])).json()["demand_gen"]
    named = await api.put("/api/v2/lead-scoring/roles", headers=raghav[1], json={"people": {"send": [str(vinay[0])]}})
    assert named.status_code == 200
    assert "send" in (await api.get(f"{BASE}/menu", headers=vinay[1])).json()["demand_gen"]
    assert "send" not in (await api.get(f"{BASE}/menu", headers=harika[1])).json()["demand_gen"]
