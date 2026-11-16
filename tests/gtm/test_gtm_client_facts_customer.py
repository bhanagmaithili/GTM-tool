"""Approved facts (P-27): the customer may be any account or a typed name that is not in the CRM; a fact needs one or the other."""
from __future__ import annotations

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_user, token_for
from tests.gtm.test_gtm_client_facts import MARKETING, SOURCE, URL, _marketer

__all__ = ["MARKETING"]


async def test_a_customer_can_be_any_account_in_the_crm_without_a_closed_won_deal(api, db_session):
    _, mine = await _marketer(db_session)
    darwin = await make_account(db_session, name="Darwinbox Digital")  # no deal at all
    listed = (await api.get(f"{URL}/customers?q=darwin", headers=mine)).json()
    assert [c["name"] for c in listed] == ["Darwinbox Digital"]
    made = await api.post(URL, headers=mine, json={"account_id": str(darwin), "claim": "Went live in 6 weeks", "value": "6 weeks", "source_url": SOURCE})
    assert made.status_code == 201, made.text
    body = made.json()
    assert (body["account"]["name"], body["customer"]) == ("Darwinbox Digital", "Darwinbox Digital")
    assert (await api.post(URL, headers=mine, json={"account_id": "00000000-0000-0000-0000-000000000001", "claim": "x"})).status_code == 404  # an account that does not exist


async def test_a_customer_that_is_only_a_typed_name_works_and_a_fact_needs_one_or_the_other(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    assert (await api.post(URL, headers=mine, json={"claim": "No customer at all"})).status_code == 422
    assert (await api.post(URL, headers=mine, json={"customer_name": "   ", "claim": "Blank name"})).status_code == 422

    made = await api.post(URL, headers=mine, json={"customer_name": " Keka HR ", "claim": "Cut setup from 10 to 4 weeks", "value": "4 weeks", "source_url": SOURCE})
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["account"] is None and body["customer"] == "Keka HR"
    approved = await api.post(f"{URL}/{body['id']}/approve", headers=theirs)
    assert approved.status_code == 200 and approved.json()["usable"] is True

    shown = (await api.get(URL, headers=mine)).json()
    assert [(f["customer"], f["account"]) for f in shown] == [("Keka HR", None)]
    studio = await api.get(f"{URL}/for-studio?customer_name=keka hr", headers=mine)  # asked for by name, any letter case
    assert studio.status_code == 200 and studio.json()["account"] is None and [f["claim"] for f in studio.json()["facts"]] == ["Cut setup from 10 to 4 weeks"]
    assert (await api.get(f"{URL}/for-studio", headers=mine)).status_code == 422  # neither an account nor a name


async def test_a_typed_name_fact_may_be_linked_to_any_piece_and_nobody_outside_marketing_reaches_it(api, db_session):
    _, mine = await _marketer(db_session)
    fid = (await api.post(URL, headers=mine, json={"customer_name": "Abrigo", "claim": "Saved 30 hours a week"})).json()["id"]
    linked = await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Pillar page", "fact_ids": [fid]})  # no customer on the piece: a typed-name fact is not tied to an account
    assert linked.status_code == 201, linked.text
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [
                await api.get(f"{URL}/for-studio?customer_name=Abrigo", headers=headers), await api.get(f"{URL}/customers", headers=headers),
                await api.post(URL, headers=headers, json={"customer_name": "X", "claim": "y"}), await api.get(f"{URL}/{fid}", headers=headers),
            ]  # fmt: skip
            assert [c.status_code for c in calls] == [403] * 4, (role, headers.get(workspace.HEADER))
