"""Named-only permissions (marketing_admin, tier1_approve): the CEO has them by role, everyone else only by a grant made BY NAME, and the API enforces it, not just the screen."""
from __future__ import annotations

from tests.gtm.factories import bearer, make_user, token_for

BASE = "/api/v2/access"


async def _who(db_session, role):
    user = await make_user(db_session, role=role)
    return user, token_for(user, role)


async def test_a_role_wide_grant_of_a_named_only_permission_is_refused(api, db_session):
    _, admin = await _who(db_session, "admin")
    for cap in ("tier1_approve", "marketing_admin"):
        refused = await api.put(f"{BASE}/roles", json={"roles": {"sales_head": {cap: True}}}, headers=bearer(admin))
        assert refused.status_code == 422, cap
    ok = await api.put(f"{BASE}/roles", json={"roles": {"ae": {"work_event_leads": True}}}, headers=bearer(admin))
    assert ok.status_code == 200  # other permissions still work


async def test_an_admin_cannot_give_themselves_a_named_only_permission_but_the_ceo_can_give_it(api, db_session):
    admin_user, admin = await _who(db_session, "admin")
    ceo_user, ceo = await _who(db_session, "ceo")
    for cap in ("tier1_approve", "marketing_admin"):
        assert (await api.put(f"{BASE}/people/{admin_user}", json={"capability": cap, "allowed": True}, headers=bearer(admin))).status_code == 403, cap
    given = await api.put(f"{BASE}/people/{admin_user}", json={"capability": "tier1_approve", "allowed": True}, headers=bearer(ceo))
    assert given.status_code == 200
    mine = next(p for p in given.json()["people"] if p["user"]["id"] == str(admin_user))
    assert "tier1_approve" in mine["effective"] and "marketing_admin" not in mine["effective"]  # shown as holding only what was granted
    other_user, _ = await _who(db_session, "superadmin")
    seen = (await api.get(f"{BASE}/permissions", headers=bearer(ceo))).json()
    other = next(p for p in seen["people"] if p["user"]["id"] == str(other_user))
    assert "tier1_approve" not in other["effective"] and "marketing_admin" not in other["effective"]
    own = await api.put(f"{BASE}/people/{admin_user}", json={"capability": "tier1_approve", "allowed": None}, headers=bearer(admin))
    assert own.status_code == 403  # a holder never changes their own grant: only the CEO does
    third_user, _ = await _who(db_session, "superadmin")
    assert (await api.put(f"{BASE}/people/{third_user}", json={"capability": "tier1_approve", "allowed": True}, headers=bearer(admin))).status_code == 403  # holding tier1_approve is not the right to give it: only the CEO or a marketing_admin holder gives it
    assert ceo_user
