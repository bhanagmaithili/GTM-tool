"""Industry filter on Accounts (R14, 14 Nov 2026): industries found by their words, picked exactly or as a rule, blank as its own choice."""
from __future__ import annotations

from gtm.modules.accounts import industry
from tests.gtm.factories import bearer, make_account, make_user, token_for


def test_fold_ignores_case_spacing_and_punctuation():
    assert industry.fold("  Software,  Development & IT ") == "software development it"


async def test_the_industries_to_pick_from_and_the_accounts_they_narrow_to(api, db_session):
    admin = await make_user(db_session, role="admin", name="Industry Admin")
    token = bearer(token_for(admin, "admin"))
    a = await make_account(db_session, name="Soft A", domain="softa.com", industry="Software", assigned_to_id=admin)
    b = await make_account(db_session, name="Soft B", domain="softb.com", industry="software ", assigned_to_id=admin)
    c = await make_account(db_session, name="Dev C", domain="devc.com", industry="Software Development", assigned_to_id=admin)
    d = await make_account(db_session, name="Bank D", domain="bankd.com", industry="Banking", assigned_to_id=admin)
    e = await make_account(db_session, name="Blank E", domain="blanke.com", industry=None, assigned_to_id=admin)
    await db_session.commit()

    picked = (await api.get("/api/v2/accounts/industries", params={"q": "software"}, headers=token)).json()
    assert {row["industry"].strip().lower(): row["accounts"] for row in picked} == {"software": 2, "software development": 1}
    everything = (await api.get("/api/v2/accounts/industries", headers=token)).json()
    assert everything[0] == {"industry": "(No industry)", "accounts": 1}

    async def found(**params):
        response = await api.get("/api/v2/accounts", params={"limit": 50, **params}, headers=token)
        assert response.status_code == 200, response.text
        return {row["id"] for row in response.json()["items"]}

    assert await found(industry="SOFTWARE") == {str(a), str(b)}  # exactly that industry, any case and spacing
    assert await found(industry_contains="software") == {str(a), str(b), str(c)}
    assert await found(industry=["Banking", "(No industry)"]) == {str(d), str(e)}
    assert await found(industry_contains="development software") == {str(c)}  # all the words, any order
