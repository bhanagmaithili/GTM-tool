"""Accounts module: the list population and filters, the record, edits, conflicts and history."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import text

from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for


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
    sales_only = await _ids(api, token, origin="sales")
    everything = await _ids(api, token, origin="all")

    # Every account, whatever its source (Rakesh, 5 Nov: "Yes, show them"); Source narrows it.
    assert {str(sales), str(marketing)} <= default and default == everything
    assert inbound == {str(marketing)}
    assert str(sales) in sales_only and str(marketing) not in sales_only
    assert await _ids(api, token, q="Inbound") == {str(marketing)}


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


async def test_an_open_deal_keeps_an_account_in_the_list_whatever_would_hide_it(api, db_session):
    token = token_for(await make_user(db_session))
    hidden = '{"clickup_import": {"hidden_from_account_sourcing": true}}'
    hides = ({"lead_origin": "marketing"}, {"lead_origin": "marketing", "account_status": "not_a_fit"}, {"account_status": "dnd"}, {"enrichment_sources": hidden})
    shown, kept_out = [], []
    for hide in hides:
        shown.append(str(await make_account(db_session, name="Live deal", **hide)))
        await make_deal(db_session, uuid.UUID(shown[-1]), stage="demo_scheduled")
        kept_out.append(str(await make_account(db_session, name="Live deal gone", **hide)))
        await make_deal(db_session, uuid.UUID(kept_out[-1]), stage="demo_scheduled", deleted_at=datetime(2026, 1, 1))
        for stage in ("closed_lost", "not_a_fit", "reprospect", "cold"):
            kept_out.append(str(await make_account(db_session, name="Not open", **hide)))
            await make_deal(db_session, uuid.UUID(kept_out[-1]), stage=stage)

    # The Sales source, which hides marketing-only accounts without an open deal, as the default did until 5 Nov.
    listed = await _ids(api, token, limit=200, origin="sales")
    summary = (await api.get("/api/v2/accounts/summary", params={"origin": "sales"}, headers=bearer(token))).json()

    assert set(shown) <= listed
    assert not set(kept_out) & listed
    assert summary["total"] == len(listed)


async def test_a_custom_open_stage_counts_as_an_open_deal(api, db_session):
    token = token_for(await make_user(db_session))
    marketing_lead = await make_account(db_session, name="Inbound lead", lead_origin="marketing")
    await make_deal(db_session, marketing_lead, stage="new_stage_18")

    assert str(marketing_lead) in await _ids(api, token)


async def test_the_open_deal_filter_finds_deals_with_no_owner(api, db_session):
    token = token_for(await make_user(db_session))
    unowned = await make_account(db_session, name="Deal, no owner")
    await make_deal(db_session, unowned)
    parked_deal = await make_account(db_session, name="Reprospect, no owner")
    await make_deal(db_session, parked_deal, stage="reprospect")

    found = await _ids(api, token, open_deal="true", ae=["__unassigned__"])

    assert str(unowned) in found and str(parked_deal) not in found


async def test_a_live_won_deal_makes_an_account_a_customer(api, db_session):
    token = token_for(await make_user(db_session))
    won = await make_account(db_session, name="Won")
    await make_deal(db_session, won, stage="closed_won")
    undone = await make_account(db_session, name="Won then deleted")
    await make_deal(db_session, undone, stage="closed_won", deleted_at=datetime(2026, 1, 1))
    lost = await make_account(db_session, name="Lost")
    await make_deal(db_session, lost, stage="closed_lost")

    items = (await api.get("/api/v2/accounts", params={"limit": 200}, headers=bearer(token))).json()["items"]
    customer = {item["id"]: item["is_customer"] for item in items}
    detail = (await api.get(f"/api/v2/accounts/{won}", headers=bearer(token))).json()

    assert customer[str(won)] is True and customer[str(undone)] is False and customer[str(lost)] is False
    assert detail["is_customer"] is True


async def test_mine_includes_the_accounts_of_my_open_deals(api, db_session):
    rep = await make_user(db_session, role="ae")
    token = token_for(rep, "ae")
    other = await make_user(db_session, role="ae", email="other-rep@example.test")
    as_ae = await make_account(db_session, name="My deal, their account", assigned_to_id=other)
    await make_deal(db_session, as_ae, assigned_to_id=rep)
    as_sdr = await make_account(db_session, name="My SDR deal", lead_origin="marketing")
    await make_deal(db_session, as_sdr, sdr_id=rep)
    closed = await make_account(db_session, name="My closed deal", assigned_to_id=other)
    await make_deal(db_session, closed, stage="closed_lost", assigned_to_id=rep)
    theirs = await make_account(db_session, name="Their deal", assigned_to_id=other)
    await make_deal(db_session, theirs, assigned_to_id=other)

    mine = await _ids(api, token, mine="true")

    assert {str(as_ae), str(as_sdr)} <= mine
    assert not {str(closed), str(theirs)} & mine


async def test_summary_counts_the_filtered_population(api, db_session):
    token = token_for(await make_user(db_session))
    hot = await make_account(db_session, name="Hot", icp_tier="hot", disposition="working")
    await make_account(db_session, name="Warm", icp_tier="warm")
    await make_prospect(db_session, hot)
    await make_prospect(db_session, hot)

    summary = (await api.get("/api/v2/accounts/summary", params={"q": "Hot"}, headers=bearer(token))).json()

    assert summary | {"journey": []} == {
        "total": 1, "hot": 1, "warm": 0, "engaged": 1, "unresolved_domains": 0, "unenriched": 1, "prospects": 2,
        "tier_a": 0, "tier_b": 0, "intent_high": 0, "outreach_late": 0, "outreach_on_time": 0, "outreach_none": 1, "intent_hot": 0, "intent_warm": 0, "journey": [], "never_touched": 1, "researched": 0, "target": 0, "watch": 0,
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


async def test_a_status_filter_shows_every_account_with_it_marketing_only_ones_too(api, db_session):
    """Verify, 5 Nov: Status = Not a fit left out Fitch Solutions, a marketing-only account marked Not a fit by the verdict sheet."""
    from gtm.modules.accounts import not_a_fit
    from gtm.modules.accounts.models import AccountRecord
    from gtm.platform.types import utc_now_naive

    admin = await make_user(db_session, role="admin")
    ae = await make_user(db_session, role="ae", name="Bhavya Rao")
    sales = await make_account(db_session, name="Sales Co", assigned_to_id=ae)
    inbound = await make_account(db_session, name="Fitch Solutions", lead_origin="marketing", assigned_to_id=ae)
    live = await make_account(db_session, name="Still Live", lead_origin="marketing", assigned_to_id=ae)
    for company in (sales, inbound):
        await not_a_fit.mark(db_session, await db_session.get(AccountRecord, company), "Rakesh verdict (3 Nov): Reject", admin, utc_now_naive())
    await db_session.commit()
    token = token_for(admin, "admin")
    assert await _ids(api, token, status=["not_a_fit"]) >= {str(sales), str(inbound)}
    assert str(live) in await _ids(api, token) and str(live) not in await _ids(api, token, origin="sales")


async def test_a_customer_is_listed_even_when_an_import_hid_it(api, db_session):
    """Verify, 5 Nov: Mobisy, a customer with nobody on it, was in global search but not in Accounts."""
    import json

    from tests.gtm.factories import make_deal

    admin = await make_user(db_session, role="admin")
    hidden = json.dumps({"clickup_import": {"hidden_from_account_sourcing": True}})
    customer = await make_account(db_session, name="Mobisy", enrichment_sources=hidden)
    await make_deal(db_session, customer, stage="closed_won")
    placeholder = await make_account(db_session, name="Placeholder", enrichment_sources=hidden)
    await db_session.commit()
    token = token_for(admin, "admin")
    listed = await _ids(api, token, origin="all")
    assert str(customer) in listed and str(placeholder) not in listed
    assert str(customer) in await _ids(api, token, status=["customer"])
