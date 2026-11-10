"""One deal per account (Rakesh, 10 Nov): a second open deal at an account is refused unless it is a labelled separate deal."""
from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import text

from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for


@pytest.fixture
async def v1_api(db_session):
    from app.database import get_session
    from app.main import app

    async def same_session():
        yield db_session

    app.dependency_overrides[get_session] = same_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=True), base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_session, None)


async def _scene(session, domain="hirevue.example"):
    ae = await make_user(session, role="ae", name="Ada")
    account = await make_account(session, name="HireVue", domain=domain, assigned_to_id=ae)
    return ae, account


def _new(account, name, **extra):
    return {"name": name, "company_id": str(account), "stage": "demo_scheduled", **extra}


async def _count(session, account) -> int:
    return await session.scalar(text("SELECT count(*) FROM deals WHERE company_id = :c AND deleted_at IS NULL"), {"c": account})


async def test_a_second_deal_at_the_account_is_refused_whatever_it_is_called(db_session, v1_api):
    ae, account = await _scene(db_session)
    await make_deal(db_session, account, name="HireVue - Beacon", stage="demo_scheduled", assigned_to_id=ae)
    await db_session.commit()
    answer = await v1_api.post("/api/v1/deals/", json=_new(account, "HireVue (Sam)"), headers=bearer(token_for(ae, "ae")))  # the HireVue case: another name
    assert answer.status_code == 409, answer.text
    body = answer.json()
    assert body["existing_deal"]["name"] == "HireVue - Beacon" and "same account" in body["existing_deal"]["why"] and len(body["existing_deals"]) == 1
    assert await _count(db_session, account) == 1


async def test_the_old_create_anyway_flag_is_no_way_round_it(db_session, v1_api):
    ae, account = await _scene(db_session)
    await make_deal(db_session, account, name="HireVue - Beacon", stage="demo_scheduled", assigned_to_id=ae)
    await db_session.commit()
    answer = await v1_api.post("/api/v1/deals/", json=_new(account, "HireVue (Sam)", confirm_duplicate=True), headers=bearer(token_for(ae, "ae")))
    assert answer.status_code == 409 and await _count(db_session, account) == 1


async def test_a_closed_deal_does_not_stand_in_the_way_and_the_first_deal_is_made(db_session, v1_api):
    ae, account = await _scene(db_session)
    await make_deal(db_session, account, name="HireVue - old", stage="closed_lost", assigned_to_id=ae)
    await db_session.commit()
    answer = await v1_api.post("/api/v1/deals/", json=_new(account, "HireVue - Beacon"), headers=bearer(token_for(ae, "ae")))
    assert answer.status_code == 201, answer.text
    assert answer.json()["separate_label"] is None


async def test_a_deal_at_another_record_with_the_same_domain_counts_as_the_same_account(db_session, v1_api):
    ae, first = await _scene(db_session, "hirevue.example")
    second = await make_account(db_session, name="HireVue Inc", domain="hirevue.example2", assigned_to_id=ae)
    await db_session.execute(text("UPDATE companies SET additional_domains = CAST(:d AS jsonb) WHERE id = :id"), {"d": '["hirevue.example"]', "id": second})
    await make_deal(db_session, first, name="HireVue - Beacon", stage="demo_scheduled", assigned_to_id=ae)
    await db_session.commit()
    answer = await v1_api.post("/api/v1/deals/", json=_new(second, "HireVue Inc"), headers=bearer(token_for(ae, "ae")))
    assert answer.status_code == 409, answer.text
    assert any(why.startswith("same domain") for why in answer.json()["existing_deal"]["why"])


async def test_a_separate_deal_needs_its_label_and_a_second_one_with_that_label_is_refused(db_session, v1_api):
    ae, account = await _scene(db_session)
    await make_deal(db_session, account, name="FIS - GetPaid", stage="demo_done", assigned_to_id=ae)
    await db_session.commit()
    headers = bearer(token_for(ae, "ae"))
    made = await v1_api.post("/api/v1/deals/", json=_new(account, "FIS - Integrity", separate_label="  Integrity  "), headers=headers)
    assert made.status_code == 201 and made.json()["separate_label"] == "Integrity"
    again = await v1_api.post("/api/v1/deals/", json=_new(account, "FIS - Integrity 2", separate_label="integrity"), headers=headers)
    assert again.status_code == 409 and "Integrity" in again.json()["detail"]
    other = await v1_api.post("/api/v1/deals/", json=_new(account, "FIS - Pilot", separate_label="Pilot"), headers=headers)
    assert other.status_code == 201 and await _count(db_session, account) == 3


async def test_labelled_deals_alone_leave_room_for_the_accounts_own_deal(db_session, v1_api):
    ae, account = await _scene(db_session)
    await make_deal(db_session, account, name="IBS - Pilot", stage="poc_wip", assigned_to_id=ae, separate_label="Pilot")
    await db_session.commit()
    answer = await v1_api.post("/api/v1/deals/", json=_new(account, "IBS - Beacon"), headers=bearer(token_for(ae, "ae")))
    assert answer.status_code == 201, answer.text


async def test_the_warning_can_be_asked_for_as_soon_as_the_account_is_picked(db_session, v1_api):
    ae, account = await _scene(db_session)
    open_deal = await make_deal(db_session, account, name="HireVue - Beacon", stage="demo_scheduled", assigned_to_id=ae)
    await make_deal(db_session, account, name="HireVue - Pilot", stage="poc_wip", assigned_to_id=ae, separate_label="Pilot")
    await db_session.commit()
    headers = bearer(token_for(ae, "ae"))
    found = await v1_api.get("/api/v1/deals/similar", params={"company_id": str(account), "name": "HireVue Beacon"}, headers=headers)
    assert found.status_code == 200, found.text
    assert [d["id"] for d in found.json()] == [str(open_deal)] and "similar name" in found.json()[0]["why"]
    assert (await v1_api.get("/api/v1/deals/similar", params={"company_id": str(account), "separate_label": "Pilot"}, headers=headers)).json()[0]["separate_label"] == "Pilot"
    assert (await v1_api.get("/api/v1/deals/similar", params={"company_id": str(account), "separate_label": "Other"}, headers=headers)).json() == []


async def test_converting_a_prospect_joins_the_open_deal_instead_of_starting_a_second(db_session):
    from app.models.user import User
    from app.services.tasks import apply_task_action

    ae, account = await _scene(db_session)
    open_deal = await make_deal(db_session, account, name="HireVue - Beacon", stage="demo_scheduled", assigned_to_id=ae)
    prospect = await make_prospect(db_session, account, first_name="Dana", last_name="Roe")
    await db_session.commit()
    user = await db_session.get(User, ae)
    task = SimpleNamespace(id=None, recommended_action="convert_contact_to_deal", action_payload={"contact_id": str(prospect)}, title="", entity_type=None)
    result = await apply_task_action(db_session, task, user)
    assert result["deal_id"] == str(open_deal) and "open deal" in result["message"]
    assert await _count(db_session, account) == 1
    assert await db_session.scalar(text("SELECT count(*) FROM deal_contacts WHERE deal_id = :d AND contact_id = :c"), {"d": open_deal, "c": prospect}) == 1
