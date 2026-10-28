"""Role-based access, rebuilt (owner decisions, 2026-10-27): one permission list, personal grants, and the access log."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from gtm.platform.identity import LEGACY_MANAGE_TEAM, capabilities_for, resolve_role
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for


def test_a_role_with_the_old_manage_team_power_gets_every_part_of_it():
    assert set(LEGACY_MANAGE_TEAM) <= resolve_role("ae", {"ae": {"manage_team": True}})
    assert "manage_users" not in resolve_role("ae", {"ae": {"manage_team": True, "manage_users": False}})
    assert resolve_role("agency", {}) == frozenset()  # the agency isn't in-team: not even exports
    assert "export_data" in resolve_role("sdr", {}) and "prospect_migration" in resolve_role("sdr", {})
    assert resolve_role("superadmin", {}) >= {"view_audit_log", "manage_users"}


async def test_admins_give_one_person_a_permission_on_top_of_their_role_and_it_is_logged(api, db_session):
    admin_id = await make_user(db_session, role="admin")
    admin = token_for(admin_id, "admin")
    raghav = await make_user(db_session, role="marketing", name="Raghav")
    marketer = token_for(raghav, "marketing")
    assert "manage_users" not in await capabilities_for(db_session, "marketing", raghav)

    give = {"capability": "manage_users", "allowed": True}
    assert (await api.put(f"/api/v2/access/people/{raghav}", json=give, headers=bearer(marketer))).status_code == 403
    view = (await api.put(f"/api/v2/access/people/{raghav}", json=give, headers=bearer(admin))).json()
    person = next(p for p in view["people"] if p["user"]["id"] == str(raghav))
    assert person["personal"] == {"manage_users": True} and "manage_users" in person["effective"]
    assert "manage_users" in await capabilities_for(db_session, "marketing", raghav)
    me = (await api.get("/api/v2/me", headers=bearer(marketer))).json()
    assert "manage_users" in me["capabilities"]

    take = {"capability": "export_data", "allowed": False}
    await api.put(f"/api/v2/access/people/{raghav}", json=take, headers=bearer(admin))
    assert "export_data" not in await capabilities_for(db_session, "marketing", raghav)
    back = {"capability": "export_data", "allowed": None}
    await api.put(f"/api/v2/access/people/{raghav}", json=back, headers=bearer(admin))
    assert "export_data" in await capabilities_for(db_session, "marketing", raghav)

    roles = await api.put("/api/v2/access/roles", json={"roles": {"sdr": {"run_pre_meeting_intel": True}}}, headers=bearer(admin))
    assert "run_pre_meeting_intel" in roles.json()["roles"]["sdr"]
    assert (await api.put("/api/v2/access/roles", json={"roles": {"admin": {"export_data": False}}}, headers=bearer(admin))).status_code == 422

    log = (await api.get("/api/v2/access/log", headers=bearer(admin))).json()["items"]
    assert [e["action"] for e in log][:4] == ["role_permissions", "personal_permission", "personal_permission", "personal_permission"]
    assert (await api.get("/api/v2/access/log", headers=bearer(marketer))).status_code == 403
    # The log only grows.
    entry = log[0]["id"]
    try:
        async with db_session.begin_nested():
            await db_session.execute(text("DELETE FROM access_events WHERE id = :id"), {"id": entry})
        raise AssertionError("an access event was deleted")
    except Exception as exc:  # noqa: BLE001 - the trigger's error
        assert "append-only" in str(exc)


async def test_lead_approval_is_a_permission_anyone_can_be_given(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    annie = await make_user(db_session, role="marketing", name="Annie")
    lead = await insert_row(db_session, "inbound_leads", source="api", status="pending", email="ada@newco.example", first_name="Ada", domain="newco.example")
    decision = {"status": "rejected", "reason": "Not our ICP"}
    url = f"/api/v2/intake/leads/{lead}/decision"
    assert (await api.post(url, json=decision, headers=bearer(token_for(annie, "marketing")))).status_code == 403
    await api.put(f"/api/v2/access/people/{annie}", json={"capability": "approve_leads", "allowed": True}, headers=bearer(admin))
    assert (await api.post(url, json=decision, headers=bearer(token_for(annie, "marketing")))).status_code == 204


async def test_exports_need_the_permission_and_are_logged_and_the_agency_cannot_export(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae = token_for(await make_user(db_session, role="ae"), "ae")
    agency = token_for(await make_user(db_session, role="agency"), "agency")
    note = {"what": "pipeline-deals-visible-2026-10-27.csv", "rows": 128}
    assert (await api.post("/api/v2/access/exports", json=note, headers=bearer(ae))).status_code == 204
    assert (await api.post("/api/v2/access/exports", json=note, headers=bearer(agency))).status_code == 403
    assert (await api.post("/api/v2/accounts/export", json={"ids": []}, headers=bearer(agency))).status_code == 403
    exports = (await api.get("/api/v2/access/log?action=export", headers=bearer(admin))).json()["items"]
    assert exports and exports[0]["summary"] == "Exported 128 rows: pipeline-deals-visible-2026-10-27.csv"


async def test_removing_a_teammate_keeps_their_access_log_entries(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    leaver = await make_user(db_session, role="sdr", name="Leaver")
    note = {"what": "prospects-2026-10-27.csv", "rows": 12}
    assert (await api.post("/api/v2/access/exports", json=note, headers=bearer(token_for(leaver, "sdr")))).status_code == 204
    await db_session.execute(text("DELETE FROM users WHERE id = :id"), {"id": leaver})
    entry = (await api.get("/api/v2/access/log?action=export", headers=bearer(admin))).json()["items"][0]
    assert entry["summary"] == "Exported 12 rows: prospects-2026-10-27.csv" and entry["actor"]["name"] == "Former teammate"


async def test_the_agency_works_only_its_own_accounts_and_prospects_and_never_sees_deals(api, db_session):
    agency_id = await make_user(db_session, role="agency", name="Outside SDR")
    agency = bearer(token_for(agency_id, "agency"))
    ae = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    ours = await make_account(db_session, name="Ours Inc", sdr_id=agency_id)
    theirs = await make_account(db_session, name="Theirs Inc")
    on_ours = await make_prospect(db_session, ours, first_name="Ada")
    given = await make_prospect(db_session, theirs, first_name="Cy", assigned_to_id=agency_id)
    elsewhere = await make_prospect(db_session, theirs, first_name="Bo")
    deal = await make_deal(db_session, theirs)

    assert [a["name"] for a in (await api.get("/api/v2/accounts", headers=agency)).json()["items"]] == ["Ours Inc"]
    assert {"Ours Inc", "Theirs Inc"} <= {a["name"] for a in (await api.get("/api/v2/accounts", headers=ae)).json()["items"]}
    assert (await api.get(f"/api/v2/accounts/{ours}", headers=agency)).status_code == 200
    assert (await api.get(f"/api/v2/accounts/{theirs}", headers=agency)).status_code == 404
    assert (await api.get(f"/api/v2/accounts/{ours}/opportunity", headers=agency)).status_code == 403
    prospects = {p["id"] for p in (await api.get("/api/v2/prospects?q=", headers=agency)).json()["items"]}
    assert prospects == {str(on_ours), str(given)}
    assert (await api.get(f"/api/v2/timeline/prospects/{elsewhere}", headers=agency)).status_code == 404
    assert (await api.get(f"/api/v2/calls?prospect_id={elsewhere}", headers=agency)).status_code == 404
    assert (await api.get(f"/api/v2/tasks?entity_type=contact&entity_id={given}", headers=agency)).status_code == 200
    # Deals, the team's views and the team's areas are refused.
    for url in ("/api/v2/deals", f"/api/v2/timeline/deals/{deal}", f"/api/v2/calls?deal_id={deal}", "/api/v2/tasks/queue?scope=team",
                "/api/v2/meetings?scope=team", "/api/v2/plan/me", "/api/v2/analytics/outcomes", "/api/v2/intake/leads", "/api/v2/assistant/threads"):
        assert (await api.get(url, headers=agency)).status_code == 403, url
    assert (await api.get("/api/v2/intake/leads", headers=ae)).status_code == 200
    me = (await api.get("/api/v2/me", headers=agency)).json()
    assert me["in_team"] is False
    assert (await api.get("/api/v2/me", headers=ae)).json()["in_team"] is True


async def test_the_classic_api_refuses_the_agency_the_team_areas_and_other_peoples_records(db_session):
    from starlette.requests import Request

    from app.core import agency_gate
    from app.core.exceptions import ForbiddenError, NotFoundError
    from app.models.user import User

    agency_id = await make_user(db_session, role="agency")
    agency = User(id=agency_id, email="outside@agency.example", name="Outside", role="agency", is_active=True)
    ae = User(id=await make_user(db_session, role="ae"), email="ae@beacon.li", name="AE", role="ae", is_active=True)
    ours = await make_account(db_session, sdr_id=agency_id)
    elsewhere = await make_prospect(db_session, await make_account(db_session))

    def request(method: str, path: str, query: str = "", **path_params: str) -> Request:
        return Request({"type": "http", "method": method, "path": path, "query_string": query.encode(), "headers": [], "path_params": path_params})

    for refused in (request("GET", "/api/v1/deals/"), request("GET", "/api/v1/companies/"), request("GET", "/api/v1/meetings/"),
                    request("GET", "/api/v1/search/global", "q=acme"), request("POST", "/api/v1/zippy/chat"), request("GET", "/api/v1/contacts/"),
                    request("GET", "/api/v1/account-sourcing/export"), request("DELETE", f"/api/v1/contacts/{elsewhere}", contact_id=str(elsewhere))):
        try:
            await agency_gate.check(refused, db_session, agency)
            raise AssertionError(f"{refused.url.path} let the agency in")
        except ForbiddenError:
            pass
    try:
        await agency_gate.check(request("POST", f"/api/v1/outreach/generate/{elsewhere}", contact_id=str(elsewhere)), db_session, agency)
        raise AssertionError("another rep's prospect let the agency in")
    except NotFoundError:
        pass
    await agency_gate.check(request("GET", f"/api/v1/signals/company/{ours}", company_id=str(ours)), db_session, agency)
    # Its own work saves through the classic record routes: a logged call, a status, a follow-up.
    mine = await make_prospect(db_session, ours)
    await agency_gate.check(request("PUT", f"/api/v1/contacts/{mine}", contact_id=str(mine)), db_session, agency)
    await agency_gate.check(request("PUT", f"/api/v1/account-sourcing/contacts/{mine}", contact_id=str(mine)), db_session, agency)
    try:
        await agency_gate.check(request("PUT", f"/api/v1/contacts/{elsewhere}", contact_id=str(elsewhere)), db_session, agency)
        raise AssertionError("another rep's prospect let the agency in")
    except NotFoundError:
        pass
    await agency_gate.check(request("GET", "/api/v1/activities/me/calls-today"), db_session, agency)
    await agency_gate.check(request("GET", "/api/v1/deals/"), db_session, ae)


async def test_whoever_runs_the_plan_sets_the_scorecard_targets_but_only_admins_change_the_rest(db_session):
    from app.api.v1.endpoints.performance import write_settings
    from app.core.exceptions import ForbiddenError
    from app.models.user import User

    john_id = await make_user(db_session, role="ae", name="John")
    john = User(id=john_id, email="john@beacon.li", name="John", role="ae", is_active=True)
    bands = {"rag_bands": {"green_min": 0.9, "amber_min": 0.6}}
    with pytest.raises(ForbiddenError):
        await write_settings(bands, db_session, john)
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'manage_plan', true)"), {"u": john_id})
    assert (await write_settings(bands, db_session, john))["rag_bands"]["green_min"] == 0.9
    # The time zone is in Settings → General, an admin's call; one key outside the plan refuses the whole change.
    for change in ({"workspace_timezone": "Asia/Kolkata"}, {**bands, "workspace_timezone": "Asia/Kolkata"}):
        with pytest.raises(ForbiddenError):
            await write_settings(change, db_session, john)
