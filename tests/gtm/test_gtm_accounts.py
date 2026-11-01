"""Accounts module: the list population and filters, the record, edits, conflicts and history."""
from __future__ import annotations

from sqlalchemy import text

from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for


async def _ids(api, token: str, **params) -> set[str]:
    response = await api.get("/api/v2/accounts", params=params, headers=bearer(token))
    assert response.status_code == 200, response.text
    return {item["id"] for item in response.json()["items"]}


async def test_parked_accounts_leave_the_list_but_stay_findable(api, db_session):
    user = await make_user(db_session)
    token = token_for(user)
    live = await make_account(db_session, name="Live Co")
    parked = await make_account(db_session, name="Parked Co", account_status="dnd")
    later = await make_account(db_session, name="Later Co", account_status="reach_out_later")

    default = await _ids(api, token)
    filtered = await _ids(api, token, status=["dnd"])
    searched = await _ids(api, token, q="Parked")

    assert {str(live), str(later)} <= default and str(parked) not in default
    assert filtered == {str(parked)}
    assert searched == {str(parked)}


async def test_marketing_accounts_have_their_own_view(api, db_session):
    token = token_for(await make_user(db_session))
    sales = await make_account(db_session, name="Sales Co")
    marketing = await make_account(db_session, name="Inbound Co", lead_origin="marketing")

    default = await _ids(api, token)
    inbound = await _ids(api, token, origin="marketing")
    everything = await _ids(api, token, origin="all")

    assert str(sales) in default and str(marketing) not in default
    assert inbound == {str(marketing)}
    assert {str(sales), str(marketing)} <= everything


async def test_hidden_clickup_placeholders_show_only_when_someone_owns_them(api, db_session):
    rep = await make_user(db_session)
    token = token_for(rep)
    hidden = '{"clickup_import": {"hidden_from_account_sourcing": true}}'
    unowned = await make_account(db_session, name="Ghost", enrichment_sources=hidden)
    owned = await make_account(db_session, name="Owned ghost", enrichment_sources=hidden, assigned_to_id=rep)

    ids = await _ids(api, token)

    assert str(owned) in ids and str(unowned) not in ids


async def test_owner_filters_support_unassigned_and_mine(api, db_session):
    rep = await make_user(db_session, role="sdr")
    token = token_for(rep, "sdr")
    mine = await make_account(db_session, name="Mine", sdr_id=rep)
    nobody = await make_account(db_session, name="Nobody's")

    assert str(mine) in await _ids(api, token, mine="true")
    assert str(nobody) not in await _ids(api, token, mine="true")
    unassigned = await _ids(api, token, sdr=["__unassigned__"])
    assert str(nobody) in unassigned and str(mine) not in unassigned


async def test_summary_counts_the_filtered_population(api, db_session):
    token = token_for(await make_user(db_session))
    hot = await make_account(db_session, name="Hot", icp_tier="hot", disposition="working")
    await make_account(db_session, name="Warm", icp_tier="warm")
    await make_prospect(db_session, hot)
    await make_prospect(db_session, hot)

    summary = (await api.get("/api/v2/accounts/summary", params={"q": "Hot"}, headers=bearer(token))).json()

    assert summary | {"journey": []} == {
        "total": 1, "hot": 1, "warm": 0, "engaged": 1, "unresolved_domains": 0, "unenriched": 1, "prospects": 2,
        "tier_a": 0, "tier_b": 0, "intent_high": 0, "intent_hot": 0, "intent_warm": 0, "journey": [], "never_touched": 1, "researched": 0, "target": 0, "watch": 0,
    }  # fmt: skip


async def test_record_shows_owners_counts_and_version(api, db_session):
    ae = await make_user(db_session, role="ae", name="Alex AE")
    account = await make_account(db_session, name="Acme", assigned_to_id=ae)
    await make_prospect(db_session, account)

    body = (await api.get(f"/api/v2/accounts/{account}", headers=bearer(token_for(ae)))).json()

    assert body["owner"]["name"] == "Alex AE"
    assert body["prospect_count"] == 1 and body["deal_count"] == 0
    assert body["version"] == 1
    assert body["created_at"].endswith("Z") or "+00:00" in body["created_at"]


async def test_only_the_accounts_reps_or_an_admin_can_edit(api, db_session):
    owner = await make_user(db_session, role="sdr")
    stranger = await make_user(db_session, role="ae")
    account = await make_account(db_session, sdr_id=owner)

    denied = await api.patch(
        f"/api/v2/accounts/{account}", json={"version": 1, "industry": "Insurance"}, headers=bearer(token_for(stranger))
    )
    allowed = await api.patch(
        f"/api/v2/accounts/{account}", json={"version": 1, "industry": "Insurance"}, headers=bearer(token_for(owner, "sdr"))
    )

    assert denied.status_code == 403
    assert allowed.status_code == 200
    assert allowed.json()["industry"] == "Insurance"
    assert allowed.json()["version"] == 2
    assert allowed.json()["provenance"]["industry"]["source"] == "manual"


async def test_a_stale_version_gets_a_conflict(api, db_session):
    admin = await make_user(db_session, role="admin")
    account = await make_account(db_session)
    token = token_for(admin, "admin")

    first = await api.patch(f"/api/v2/accounts/{account}", json={"version": 1, "why_now": "Hiring"}, headers=bearer(token))
    stale = await api.patch(f"/api/v2/accounts/{account}", json={"version": 1, "why_now": "Funding"}, headers=bearer(token))

    assert first.status_code == 200
    assert stale.status_code == 409
    assert stale.json()["current_version"] == 2


async def test_edits_are_validated(api, db_session):
    admin = await make_user(db_session, role="admin")
    account = await make_account(db_session)
    token = token_for(admin, "admin")

    bad_disposition = await api.patch(f"/api/v2/accounts/{account}", json={"version": 1, "disposition": "maybe"}, headers=bearer(token))
    unknown_field = await api.patch(f"/api/v2/accounts/{account}", json={"version": 1, "account_status": "dnd"}, headers=bearer(token))
    blank_name = await api.patch(f"/api/v2/accounts/{account}", json={"version": 1, "name": "  "}, headers=bearer(token))

    assert bad_disposition.status_code == 422
    # Status still goes through the legacy endpoint, which runs its side effects.
    assert unknown_field.status_code == 422
    assert blank_name.status_code == 422


async def test_history_names_who_changed_what_and_why(api, db_session):
    admin = await make_user(db_session, role="admin", name="Ada Admin")
    account = await make_account(db_session)
    token = token_for(admin, "admin")
    await api.patch(f"/api/v2/accounts/{account}", json={"version": 1, "industry": "Payroll"}, headers=bearer(token))
    await db_session.execute(
        text(
            "INSERT INTO account_status_history (id, company_id, from_status, to_status, changed_by_id, changed_at, reason) "
            "VALUES (gen_random_uuid(), :account, NULL, 'dnd', :admin, now(), 'Asked not to be contacted')"
        ),
        {"account": account, "admin": admin},
    )

    history = (await api.get(f"/api/v2/accounts/{account}/history", headers=bearer(token))).json()
    kinds = {entry["kind"]: entry for entry in history}

    assert kinds["changed"]["changes"]["industry"] == {"from": None, "to": "Payroll"}
    assert kinds["changed"]["actor"]["name"] == "Ada Admin"
    assert kinds["status"]["reason"] == "Asked not to be contacted"
    assert "created" in kinds


async def test_options_list_the_vocabularies(api, db_session):
    token = token_for(await make_user(db_session))
    await make_account(db_session, events=["CS Summit"])

    body = (await api.get("/api/v2/accounts/options", headers=bearer(token))).json()

    assert {"value": "dnd", "label": "DND"} in body["statuses"]
    assert "CS Summit" in body["events"]
