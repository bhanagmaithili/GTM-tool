"""Account engagement: the buying committee by role, who on the team knows the account, and how warm it is."""
from __future__ import annotations

import uuid
from datetime import timedelta

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for


async def _engagement(api, token: str, account_id) -> dict:
    response = await api.get(f"/api/v2/accounts/{account_id}/engagement", headers=bearer(token))
    assert response.status_code == 200, response.text
    return response.json()


async def test_engagement_maps_the_committee_and_the_teammates_closest_to_the_account(api, db_session):
    sdr = await make_user(db_session, role="sdr", name="Sam SDR")
    ae = await make_user(db_session, role="ae", name="Ari AE")
    token = token_for(sdr, "sdr")
    account = await make_account(db_session, name="Committee Co")
    cfo = await make_prospect(db_session, account, first_name="Cara", last_name="Fin", title="Chief Financial Officer", persona="economic_buyer")
    champion = await make_prospect(db_session, account, first_name="Chad", last_name="Ops", title="Director of Services", persona="champion")
    await make_prospect(db_session, account, first_name="Una", last_name="Known", title="Analyst")
    deal = await make_deal(db_session, account)
    now = utc_now_naive()
    # The SDR worked the account weeks ago; the AE this week, so the AE is closest.
    for days in (60, 50, 40):
        await add_activity(db_session, type="call", contact_id=champion, created_by_id=sdr, created_at=now - timedelta(days=days))
    await add_activity(db_session, type="email", contact_id=cfo, created_by_id=ae, created_at=now - timedelta(days=3))
    await add_activity(db_session, type="meeting", deal_id=deal, created_by_id=ae, created_at=now - timedelta(days=2))
    # Not touches: a stage change, and activity on another account.
    await add_activity(db_session, type="stage_change", deal_id=deal, created_by_id=sdr, created_at=now - timedelta(hours=1))
    other = await make_prospect(db_session, await make_account(db_session, name="Elsewhere"))
    await add_activity(db_session, type="call", contact_id=other, created_by_id=sdr, created_at=now)
    await insert_row(db_session, "meetings", title="Pricing review", company_id=account, scheduled_at=now + timedelta(days=1), manually_linked=False)
    await insert_row(db_session, "meetings", title="Demo", company_id=account, scheduled_at=now - timedelta(days=9), status="completed", manually_linked=False)
    await insert_row(db_session, "meetings", title="No-show", company_id=account, scheduled_at=now - timedelta(days=5), status="no_show", manually_linked=False)

    body = await _engagement(api, token, account)

    roles = {role["persona"]: role for role in body["committee"]}
    assert [person["name"] for person in roles["economic_buyer"]["people"]] == ["Cara Fin"]
    assert roles["economic_buyer"]["people"][0]["seniority"] == "exec"
    assert roles["champion"]["people"][0]["touches"] == 3
    assert [person["name"] for person in roles["unknown"]["people"]] == ["Una Known"]
    assert body["missing_roles"] == ["technical_evaluator"]
    assert (body["prospects"], body["untouched"]) == (3, 1)
    assert body["last_touch"]["channel"] == "meeting" and body["last_touch"]["by"]["name"] == "Ari AE"
    assert body["touches_30d"] == [{"channel": "email", "count": 1}, {"channel": "meeting", "count": 1}]
    assert [r["person"]["name"] for r in body["relationships"]] == ["Ari AE", "Sam SDR"]
    assert body["next_meeting"]["title"] == "Pricing review"
    assert body["meetings_held_90d"] == 1


async def test_engagement_of_an_untouched_account_and_a_missing_one(api, db_session):
    token = token_for(await make_user(db_session))
    account = await make_account(db_session, name="Quiet Co")

    body = await _engagement(api, token, account)

    assert body["last_touch"] is None and body["relationships"] == [] and body["prospects"] == 0
    assert set(body["missing_roles"]) == {"economic_buyer", "champion", "technical_evaluator"}
    missing = await api.get(f"/api/v2/accounts/{uuid.uuid4()}/engagement", headers=bearer(token))
    assert missing.status_code == 404
