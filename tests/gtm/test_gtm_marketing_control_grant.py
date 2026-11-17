"""Ask 21: marketing admins grant and remove Control panel access from Settings; without it every Control panel call answers no access."""
from __future__ import annotations

from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_marketing_control import MARKETING, URLS, _person


async def test_a_grant_from_settings_opens_the_panel_and_removing_it_closes_it(api, db_session):
    admin = await make_user(db_session, role="ceo")  # only the CEO (or a marketing admin) gives or takes this permission
    raghav, raghav_headers = await _person(db_session, "marketing_head")
    other_admin, other_admin_headers = await _person(db_session, "admin")
    await db_session.commit()
    admin_h = bearer(token_for(admin, "ceo"))
    grant = f"/api/v2/access/people/{raghav}"
    for url in URLS:
        assert (await api.get(url, headers=raghav_headers)).status_code == 403
    assert (await api.put(grant, json={"capability": "marketing_admin", "allowed": True}, headers=raghav_headers)).status_code == 403  # a non-admin cannot grant
    assert (await api.put(grant, json={"capability": "marketing_admin", "allowed": True}, headers=other_admin_headers)).status_code == 403  # an admin cannot grant it, to anyone or to themselves
    view = (await api.put(grant, json={"capability": "marketing_admin", "allowed": True}, headers=admin_h)).json()
    assert next(p for p in view["people"] if p["user"]["id"] == str(raghav))["personal"]["marketing_admin"] is True
    for url in URLS:
        assert (await api.get(url, headers=raghav_headers)).status_code in (200, 404)
    # An admin or superadmin-role person is also opened only by a personal grant.
    assert (await api.get(URLS[0], headers=other_admin_headers)).status_code == 403
    assert (await api.put(f"/api/v2/access/people/{other_admin}", json={"capability": "marketing_admin", "allowed": True}, headers=admin_h)).status_code == 200
    assert (await api.get(URLS[0], headers={**other_admin_headers, **MARKETING})).status_code in (200, 404)
    # Removing it closes the panel again.
    await api.put(grant, json={"capability": "marketing_admin", "allowed": None}, headers=admin_h)
    for url in URLS:
        assert (await api.get(url, headers=raghav_headers)).status_code == 403
