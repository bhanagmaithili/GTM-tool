"""Named-only permission (marketing_admin): the CEO has them by role, everyone else only by a grant made BY NAME, and the API enforces it, not just the screen."""
from __future__ import annotations

from tests.gtm.factories import bearer, make_user, token_for

BASE = "/api/v2/access"


async def _who(db_session, role):
    user = await make_user(db_session, role=role)
    return user, token_for(user, role)


async def test_a_role_wide_grant_of_a_named_only_permission_is_refused(api, db_session):
    _, admin = await _who(db_session, "admin")
    refused = await api.put(f"{BASE}/roles", json={"roles": {"sales_head": {"marketing_admin": True}}}, headers=bearer(admin))
    assert refused.status_code == 422
    ok = await api.put(f"{BASE}/roles", json={"roles": {"ae": {"work_event_leads": True}}}, headers=bearer(admin))
    assert ok.status_code == 200  # other permissions still work


async def test_an_admin_cannot_give_themselves_a_named_only_permission_but_the_ceo_can_give_it(api, db_session):
    admin_user, admin = await _who(db_session, "admin")
    ceo_user, ceo = await _who(db_session, "ceo")
    for cap in ("marketing_admin",):
        assert (await api.put(f"{BASE}/people/{admin_user}", json={"capability": cap, "allowed": True}, headers=bearer(admin))).status_code == 403, cap
    given = await api.put(f"{BASE}/people/{admin_user}", json={"capability": "marketing_admin", "allowed": True}, headers=bearer(ceo))
    assert given.status_code == 200
    mine = next(p for p in given.json()["people"] if p["user"]["id"] == str(admin_user))
    assert "marketing_admin" in mine["effective"]  # shown as holding it only because it was granted by name
    other_user, _ = await _who(db_session, "superadmin")
    seen = (await api.get(f"{BASE}/permissions", headers=bearer(ceo))).json()
    other = next(p for p in seen["people"] if p["user"]["id"] == str(other_user))
    assert "marketing_admin" not in other["effective"]  # another admin is not shown as holding it
    own = await api.put(f"{BASE}/people/{admin_user}", json={"capability": "marketing_admin", "allowed": None}, headers=bearer(admin))
    assert own.status_code == 403  # a holder never changes their own grant: only the CEO does
    for_other = await api.put(f"{BASE}/people/{other_user}", json={"capability": "marketing_admin", "allowed": True}, headers=bearer(admin))
    assert for_other.status_code == 200  # but may give it to someone else
    assert (await api.put(f"{BASE}/people/{other_user}", json={"capability": "marketing_admin", "allowed": None}, headers=bearer(admin))).status_code == 200  # and take it back from them
    assert (await api.put(f"{BASE}/people/{admin_user}", json={"capability": "marketing_admin", "allowed": None}, headers=bearer(ceo))).status_code == 200  # the CEO changes anyone's
    assert ceo_user
