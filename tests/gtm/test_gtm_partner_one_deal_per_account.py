"""One deal per account in Partnerships too (Rakesh, 14 Nov 2026): the New deal dialog under /partners/deals asks the same question as Sales' and the answer is partner-scoped.

A Sales deal on the same company never blocks a partner deal, nor the reverse; a partner deal in a closed partner stage doesn't count as open; Sales' answers don't change.
"""
from __future__ import annotations

import httpx
import pytest
from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for



@pytest.fixture
async def v1_api(db_session):
    from app.database import get_session
    from app.main import app

    async def same_session():
        workspace.scope(db_session, mode["workspace"])  # what the X-Workspace header does for a request, without the middleware's own database connection
        yield db_session

    mode = {"workspace": "sales"}
    app.dependency_overrides[get_session] = same_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=True), base_url="http://test") as client:
        client.mode = mode  # type: ignore[attr-defined]
        yield client
    app.dependency_overrides.pop(get_session, None)
    workspace.scope(db_session, "sales")


async def _scene(session):
    ae = await make_user(session, role="ae", name="Pia")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": ae})
    account = await make_account(session, name="Beeline", domain="beeline.example", assigned_to_id=ae)
    return ae, account, {**bearer(token_for(ae, "ae"))}


def _new(account, name, stage, **extra):
    return {"name": name, "company_id": str(account), "stage": stage, **extra}


async def test_a_second_open_partner_deal_is_refused_with_the_existing_one_named(db_session, v1_api):
    ae, account, headers = await _scene(db_session)
    await make_deal(db_session, account, name="Beeline - Partnership", stage="p_pilot_scoping", workspace="partner", assigned_to_id=ae)
    await db_session.commit()
    v1_api.mode["workspace"] = "partner"
    answer = await v1_api.post("/api/v1/deals/", json=_new(account, "Beeline (Sam)", "p_identified"), headers=headers)
    assert answer.status_code == 409, answer.text
    assert answer.json()["existing_deal"]["name"] == "Beeline - Partnership" and len(answer.json()["existing_deals"]) == 1
    similar = await v1_api.get(f"/api/v1/deals/similar?company_id={account}", headers=headers)
    assert [d["stage"] for d in similar.json()] == ["p_pilot_scoping"]


async def test_a_labelled_separate_partner_deal_is_allowed(db_session, v1_api):
    ae, account, headers = await _scene(db_session)
    await make_deal(db_session, account, name="Beeline - Partnership", stage="p_pilot_scoping", workspace="partner", assigned_to_id=ae)
    await db_session.commit()
    v1_api.mode["workspace"] = "partner"
    answer = await v1_api.post("/api/v1/deals/", json=_new(account, "Beeline - EU", "p_identified", separate_label="EU entity"), headers=headers)
    assert answer.status_code == 201, answer.text


async def test_a_sales_deal_does_not_block_a_partner_deal_nor_the_reverse(db_session, v1_api):
    ae, account, headers = await _scene(db_session)
    await make_deal(db_session, account, name="Beeline - Beacon", stage="demo_scheduled", assigned_to_id=ae)
    await db_session.commit()
    v1_api.mode["workspace"] = "partner"
    assert (await v1_api.get(f"/api/v1/deals/similar?company_id={account}", headers=headers)).json() == []
    made = await v1_api.post("/api/v1/deals/", json=_new(account, "Beeline - Partnership", "p_identified"), headers=headers)
    assert made.status_code == 201, made.text
    v1_api.mode["workspace"] = "sales"
    assert [d["name"] for d in (await v1_api.get(f"/api/v1/deals/similar?company_id={account}", headers=headers)).json()] == ["Beeline - Beacon"]  # Sales sees only its own
    refused = await v1_api.post("/api/v1/deals/", json=_new(account, "Beeline again", "demo_scheduled"), headers=headers)
    assert refused.status_code == 409 and refused.json()["existing_deal"]["name"] == "Beeline - Beacon"


@pytest.mark.parametrize("stage", ["p_lost", "p_dormant", "p_not_a_fit", "p_on_hold"])
async def test_a_partner_deal_in_a_closed_partner_stage_does_not_stand_in_the_way(db_session, v1_api, stage):
    ae, account, headers = await _scene(db_session)
    await make_deal(db_session, account, name="Beeline - Partnership", stage=stage, workspace="partner", assigned_to_id=ae)
    await db_session.commit()
    v1_api.mode["workspace"] = "partner"
    assert (await v1_api.get(f"/api/v1/deals/similar?company_id={account}", headers=headers)).json() == []
