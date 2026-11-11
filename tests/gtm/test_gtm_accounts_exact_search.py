"""Accounts search (Rakesh, 10 Nov): a plain search looks at the name, domain and owners, not industry; a pasted list is matched exactly,
case, spaces and company endings ignored, and each name says how many accounts it found."""
from __future__ import annotations

from tests.gtm.factories import bearer, make_account, make_user, token_for


async def test_plain_search_skips_industry_and_a_list_matches_names_exactly(api, db_session):
    rep = await make_user(db_session, role="sdr", name="Acct Rep")
    token = bearer(token_for(rep, "sdr"))
    enable = await make_account(db_session, name="Enable", domain="enable.com")
    privia = await make_account(db_session, name="Privia Health", domain="priviahealth.com", industry="Value-based care enablement")
    work = await make_account(db_session, name="Workforce Software, LLC", domain="workforcesoftware.com")
    await db_session.commit()

    async def found(**params) -> set[str]:
        response = await api.get("/api/v2/accounts", params={"limit": 100, **params}, headers=token)
        assert response.status_code == 200, response.text
        return {item["id"] for item in response.json()["items"]}

    assert await found(q="Enable") == {str(enable)}  # industry no longer counts
    assert await found(q="enable, privia, work force software", exact="true") == {str(enable), str(work)}
    assert await found(q="enable, priv", exact="true") == {str(enable)}  # a part of a name is not the name
    assert await found(q="enable.com, workforcesoftware.com", exact="true") == {str(enable), str(work)}
    assert await found(q="enable, priv") == {str(enable), str(privia)}  # broad: words, but only in names, domains and owners
    terms = (await api.get("/api/v2/accounts/search-terms", params={"q": "ENABLE, Nonesuch Ltd, workforce software inc"}, headers=token)).json()
    assert terms == [{"term": "ENABLE", "accounts": 1}, {"term": "Nonesuch Ltd", "accounts": 0}, {"term": "workforce software inc", "accounts": 1}]
    assert (await api.get("/api/v2/accounts/search-terms", params={"q": "Enable"}, headers=token)).json() == []


async def test_a_pasted_list_flags_the_name_no_account_has_even_with_repeats_and_endings(api, db_session):
    rep = await make_user(db_session, role="sdr", name="Acct Rep Two")
    token = bearer(token_for(rep, "sdr"))
    for name, domain in [("Zelis", "zelis.com"), ("Aavenir", "aavenir.com"), ("Alkami", "alkami.com"), ("OnShift", "onshift.com")]:
        await make_account(db_session, name=name, domain=domain)
    await db_session.commit()
    typed = "zellis, TREELIFE, Aavenir Inc, alkami, OnShift LLC, Zelis"
    response = await api.get("/api/v2/accounts/search-terms", params={"q": typed, "mine": "true"}, headers=token)
    assert response.status_code == 200, response.text
    assert {row["term"]: row["accounts"] for row in response.json()} == {"zellis": 0, "TREELIFE": 0, "Aavenir Inc": 1, "alkami": 1, "OnShift LLC": 1, "Zelis": 1}


async def test_the_summary_counts_the_same_accounts_and_people_under_a_filter(api, db_session):
    from tests.gtm.factories import make_prospect

    rep = await make_user(db_session, role="sdr", name="Summary Rep")
    token = bearer(token_for(rep, "sdr"))
    hot = await make_account(db_session, name="Hot Sum", domain="hotsum.com", icp_tier="hot", assigned_to_id=rep)
    warm = await make_account(db_session, name="Warm Sum", domain="warmsum.com", icp_tier="warm", assigned_to_id=rep)
    for account, n in ((hot, 2), (warm, 3)):
        for i in range(n):
            await make_prospect(db_session, account, email=f"p{i}@{account}.example")
    await db_session.commit()

    everyone = (await api.get("/api/v2/accounts/summary", headers=token)).json()
    assert everyone["total"] == 2 and everyone["hot"] == 1 and everyone["warm"] == 1 and everyone["prospects"] == 5
    assert everyone["outreach_none"] == 2 and everyone["outreach_late"] == 0
    narrowed = (await api.get("/api/v2/accounts/summary", params={"q": "Hot Sum, Nonesuch", "exact": "true"}, headers=token)).json()
    assert narrowed["total"] == 1 and narrowed["hot"] == 1 and narrowed["prospects"] == 2 and narrowed["outreach_none"] == 1
