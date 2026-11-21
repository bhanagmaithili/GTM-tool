"""The Marketing side menu layout (spec section 1): only Raghav, Harika and Vinay get the new menu; everyone else, the CEO and other reps included, keeps today's. Read only."""
from __future__ import annotations

from tests.gtm.test_gtm_content_plan_research import BASE, _name, _person, _team


async def test_only_raghav_harika_and_vinay_get_the_new_menu_and_everyone_else_keeps_todays(api, db_session):
    raghav, ceo, vinay, harika, other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    mahesh = await _person(db_session, "ae")
    sdr = await _person(db_session, "sdr")
    head = await _person(db_session, "marketing_head")  # a marketing head without the grant
    admin = await _person(db_session, "admin")
    get = lambda who: api.get(f"{BASE}/menu", headers=who[1])  # noqa: E731
    r = (await get(raghav)).json()
    assert r == {"new_menu": True, "content": ["plan", "research", "publish"], "workflows": True}
    h = (await get(harika)).json()
    assert h["new_menu"] is True and h["content"] == ["plan", "publish"] and h["workflows"] is False
    v = (await get(vinay)).json()
    assert v["new_menu"] is True and v["content"] == ["research"] and v["workflows"] is False
    for who in (ceo, other, mahesh, sdr, head, admin):
        got = await get(who)
        assert got.status_code == 403 or got.json() == {"new_menu": False, "content": [], "workflows": False}  # people outside Marketing are fenced out; the page reads either as "today's menu"
    assert (await api.get(f"{BASE}/menu")).status_code in (401, 403)
