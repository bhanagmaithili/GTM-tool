"""Marketing Inbound's share of the lists (main's rules, October 2026).

Shared accounts show in both views, with their marketing AE and SDR in Marketing Inbound; an old marketing account
an SDR worked before it was moved over shows in both views; a prospect with the marketing mark shows only in
Marketing Inbound.
"""
from __future__ import annotations

from datetime import datetime

from tests.gtm.factories import add_activity, bearer, make_account, make_prospect, make_user, token_for

OLD, NEW = datetime(2026, 6, 1), datetime(2026, 10, 5)


async def _rows(api, token: str, path: str = "/api/v2/accounts", **params) -> dict[str, dict]:
    response = await api.get(path, params={"limit": 200, **params}, headers=bearer(token))
    assert response.status_code == 200, response.text
    return {item["id"]: item for item in response.json()["items"]}


def _ids(*ids) -> set[str]:
    return {str(i) for i in ids}


async def test_the_account_lists_split_marketing_accounts_as_main_does(api, db_session):
    token = token_for(await make_user(db_session))
    sdr = await make_user(db_session, role="sdr")
    regular = await make_account(db_session, name="Sales Co")
    shared = await make_account(db_session, name="Shared Co", marketing_shared_at=NEW)
    fresh = await make_account(db_session, name="Fresh Inbound", lead_origin="marketing", sdr_id=sdr)
    # Moved over by an event-tag import, created before October, and an SDR worked it: both views.
    worked = await make_account(db_session, name="Old Worked", lead_origin="marketing", marketing_moved_at=NEW, created_at=OLD, sdr_id=sdr)
    by_prospect = await make_account(db_session, name="Old Worked Prospect", lead_origin="marketing", marketing_moved_at=NEW, created_at=OLD)
    await make_prospect(db_session, by_prospect, sdr_id=sdr)
    by_call = await make_account(db_session, name="Old Worked Call", lead_origin="marketing", marketing_moved_at=NEW, created_at=OLD)
    await add_activity(db_session, type="call", contact_id=await make_prospect(db_session, by_call), created_by_id=sdr)
    # Each misses one of the three: no SDR, never moved, created from October.
    idle = await make_account(db_session, name="Old Idle", lead_origin="marketing", marketing_moved_at=NEW, created_at=OLD)
    unmoved = await make_account(db_session, name="Old Unmoved", lead_origin="marketing", created_at=OLD, sdr_id=sdr)
    recent = await make_account(db_session, name="New Moved", lead_origin="marketing", marketing_moved_at=NEW, created_at=NEW, sdr_id=sdr)

    sales = set(await _rows(api, token, origin="sales"))
    inbound = set(await _rows(api, token, origin="marketing"))
    everything = set(await _rows(api, token, origin="all"))
    default = set(await _rows(api, token))

    # Source Sales is what the default list was until 5 Nov; the default now lists every account (Rakesh: "Yes, show them").
    assert sales == _ids(regular, shared, worked, by_prospect, by_call)
    assert inbound == _ids(shared, fresh, worked, by_prospect, by_call, idle, unmoved, recent)
    assert everything == sales | inbound and default == everything
    counts = (await api.get("/api/v2/accounts/summary", params={"origin": "marketing"}, headers=bearer(token))).json()
    assert counts["total"] == 8


async def test_marketing_inbound_shows_a_shared_account_with_its_marketing_owners(api, db_session):
    ae, sdr = await make_user(db_session, role="ae", name="Sourcing AE"), await make_user(db_session, role="sdr", name="Sourcing SDR")
    m_ae, m_sdr = await make_user(db_session, role="ae", name="Marketing AE"), await make_user(db_session, role="sdr", name="Marketing SDR")
    shared = await make_account(db_session, name="Shared Co", assigned_to_id=ae, sdr_id=sdr, marketing_shared_at=NEW, marketing_ae_id=m_ae, marketing_sdr_id=m_sdr)
    only = await make_account(db_session, name="Inbound Co", lead_origin="marketing", assigned_to_id=m_ae, sdr_id=m_sdr)
    token = token_for(m_sdr, "sdr")

    sales = (await _rows(api, token))[str(shared)]
    inbound = await _rows(api, token, origin="marketing")
    assert (sales["owner"]["name"], sales["sdr"]["name"], sales["shared"]) == ("Sourcing AE", "Sourcing SDR", True)
    assert (inbound[str(shared)]["owner"]["name"], inbound[str(shared)]["sdr"]["name"], inbound[str(shared)]["shared"]) == ("Marketing AE", "Marketing SDR", True)
    assert (inbound[str(only)]["sdr"]["name"], inbound[str(only)]["shared"]) == ("Marketing SDR", False)
    # "Mine" and the owner filters go by the marketing pair in Marketing Inbound, by the sourcing pair elsewhere.
    assert set(await _rows(api, token, origin="marketing", mine="true")) == _ids(shared, only)
    assert str(shared) not in await _rows(api, token, mine="true")
    assert set(await _rows(api, token, origin="marketing", ae=[str(m_ae)])) == _ids(shared, only)
    assert not await _rows(api, token, origin="marketing", ae=[str(ae)])
    assert str(shared) in await _rows(api, token, ae=[str(ae)])

    record = (await api.get(f"/api/v2/accounts/{shared}", headers=bearer(token))).json()
    assert (record["owner"]["name"], record["sdr"]["name"], record["shared"]) == ("Sourcing AE", "Sourcing SDR", True)
    assert (record["marketing_owner"]["name"], record["marketing_sdr"]["name"]) == ("Marketing AE", "Marketing SDR")
    plain = (await api.get(f"/api/v2/accounts/{only}", headers=bearer(token))).json()
    assert (plain["owner"]["name"], plain["marketing_owner"], plain["marketing_sdr"], plain["shared"]) == ("Marketing AE", None, None, False)


async def test_a_prospect_with_the_marketing_mark_shows_only_in_marketing_inbound(api, db_session):
    token = token_for(await make_user(db_session))
    sdr = await make_user(db_session, role="sdr")
    regular = await make_account(db_session, name="Sales Co")
    shared = await make_account(db_session, name="Shared Co", marketing_shared_at=NEW)
    fresh = await make_account(db_session, name="Fresh Inbound", lead_origin="marketing")
    worked = await make_account(db_session, name="Old Worked", lead_origin="marketing", marketing_moved_at=NEW, created_at=OLD, sdr_id=sdr)
    sales = await make_prospect(db_session, regular)
    sourcing = await make_prospect(db_session, shared)
    lead = await make_prospect(db_session, shared, lead_origin="marketing")
    fresh_person = await make_prospect(db_session, fresh)
    worked_person = await make_prospect(db_session, worked)
    worked_lead = await make_prospect(db_session, worked, lead_origin="marketing")
    nowhere = await make_prospect(db_session, None)

    default = set(await _rows(api, token, "/api/v2/prospects"))
    inbound = set(await _rows(api, token, "/api/v2/prospects", origin="marketing"))

    # Unmarked people at a worked marketing account show in both lists; marked people never leave Marketing Inbound.
    assert default == _ids(sales, sourcing, worked_person, nowhere)
    assert inbound == _ids(lead, fresh_person, worked_person, worked_lead)
    assert set(await _rows(api, token, "/api/v2/prospects", origin="all")) == default | inbound
    # An account's own page lists all of its people.
    assert set(await _rows(api, token, "/api/v2/prospects", account_id=str(shared))) == _ids(sourcing, lead)
    counts = (await api.get("/api/v2/prospects/summary", params={"origin": "marketing"}, headers=bearer(token))).json()
    assert counts["total"] == 4


def test_the_worked_check_runs_once_from_the_old_moved_accounts_only():
    """The lists must not hash the whole activity log: one uncorrelated IN list, built from the few moved candidates."""
    from sqlalchemy.dialects import postgresql

    from gtm.modules.accounts.marketing import outside_marketing_only

    sql = str(outside_marketing_only().compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    head, _, worked = sql.partition("companies.id IN (")
    assert worked and "activities" not in head
    assert "companies." not in worked  # not correlated with the list's rows, so Postgres builds it once
    candidates = "moved_marketing.lead_origin = 'marketing' AND moved_marketing.marketing_moved_at IS NOT NULL AND moved_marketing.created_at < '2026-10-01"
    assert worked.count(candidates) == 3  # the SDR on the account, on its prospects, and on their activities: candidates only


async def test_the_marketing_inbound_export_shows_a_shared_accounts_marketing_pair_only(api, db_session):
    import csv
    import io

    m_sdr = await make_user(db_session, role="sdr", name="Marketing SDR")
    token = token_for(await make_user(db_session))
    # A stored sourcing AE with no marketing AE: Marketing Inbound's export mustn't fall back to the sourcing name.
    await make_account(db_session, name="Shared Export Co", assigned_rep="Legacy Sourcing AE", marketing_shared_at=NEW, marketing_sdr_id=m_sdr)

    async def export(**params) -> dict[str, str]:
        response = await api.post("/api/v2/accounts/export", params={"q": "Shared Export", **params}, json={}, headers=bearer(token))
        assert response.status_code == 200, response.text
        [row] = list(csv.DictReader(io.StringIO(response.text.lstrip("﻿"))))
        return row

    inbound, sales = await export(origin="marketing"), await export()
    assert (inbound["AE"], inbound["SDR"], inbound["Source"]) == ("", "Marketing SDR", "Shared")
    assert (sales["AE"], sales["SDR"], sales["Source"]) == ("Legacy Sourcing AE", "", "Shared")
