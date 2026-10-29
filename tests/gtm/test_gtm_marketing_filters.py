"""Marketing channel filters on the Accounts and Prospects lists, and where each marketing account sits in the pipeline."""
from __future__ import annotations

from datetime import timedelta

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for


async def test_a_channel_matches_any_of_its_options_and_an_option_matches_only_itself(api, db_session):
    token = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    big = await make_account(db_session, name="Big Book Co", lead_origin="marketing", marketing_channel="linkedin_ads:Big Book Campaign")
    other = await make_account(db_session, name="Other Ad Co", lead_origin="marketing", marketing_channel="linkedin_ads:Q4 Lead Gen")
    await make_account(db_session, name="Summit Co", lead_origin="marketing", marketing_channel="events:CS Summit")
    legacy = await make_account(db_session, name="Old Events Co", lead_origin="marketing", marketing_channel="Events")  # older records hold a bare label
    await make_account(db_session, name="Sales Co")
    for account in (big, other):
        await make_prospect(db_session, account, first_name="Lin", lead_origin="marketing", marketing_channel=f"linkedin_ads:{'Big Book Campaign' if account == big else 'Q4 Lead Gen'}")

    async def names(path, *channels):
        params = [("origin", "all"), *(("channel", c) for c in channels)]
        body = (await api.get(path, params=params, headers=token)).json()
        return sorted(item["name"] for item in body["items"])

    assert await names("/api/v2/accounts", "linkedin_ads") == ["Big Book Co", "Other Ad Co"]
    assert await names("/api/v2/accounts", "linkedin_ads:Big Book Campaign") == ["Big Book Co"]
    assert await names("/api/v2/accounts", "events") == ["Old Events Co", "Summit Co"]
    assert await names("/api/v2/accounts", "linkedin_ads:Big Book Campaign", "events:CS Summit") == ["Big Book Co", "Summit Co"]
    assert len(await names("/api/v2/prospects", "linkedin_ads")) == 2
    assert len(await names("/api/v2/prospects", "linkedin_ads:big book campaign")) == 1  # case doesn't matter
    assert legacy


async def test_each_marketing_account_shows_its_live_deal_and_stage(api, db_session):
    sdr = await make_user(db_session, role="sdr")
    now = utc_now_naive()
    account = await make_account(db_session, name="Staged Co", lead_origin="marketing", marketing_channel="google_ads", marketing_added_at=now - timedelta(days=2), sdr_id=sdr)
    await make_deal(db_session, account, name="Old deal", stage="demo_scheduled", stage_entered_at=now - timedelta(days=2))
    latest = await make_deal(db_session, account, name="Staged Co - Beacon", stage="qualified_lead", stage_entered_at=now - timedelta(hours=3))
    await make_deal(db_session, account, name="Deleted", stage="closed_won", stage_entered_at=now, deleted_at=now)
    await make_account(db_session, name="No Deal Co", lead_origin="marketing", marketing_channel="google_ads", marketing_added_at=now - timedelta(days=1))

    rows = {r["name"]: r for r in (await api.get("/api/v2/marketing/accounts", params={"days": 30}, headers=bearer(token_for(sdr, "sdr")))).json()}
    assert rows["Staged Co"]["deal"] == {"id": str(latest), "name": "Staged Co - Beacon", "stage": "qualified_lead", "stage_label": "QUALIFIED LEAD", "stage_group": "active"}
    assert rows["No Deal Co"]["deal"] is None
