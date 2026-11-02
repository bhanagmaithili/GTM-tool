"""Role-based access, rebuilt (owner decisions, 2026-10-27): one permission list, personal grants, and the access log."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from gtm.platform.identity import LEGACY_MANAGE_TEAM, capabilities_for, resolve_role
from tests.gtm.factories import bearer, insert_row, make_user, token_for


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


async def test_exports_need_the_permission_and_are_logged(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae = token_for(await make_user(db_session, role="ae"), "ae")
    marketer = await make_user(db_session, role="marketing")
    note = {"what": "pipeline-deals-visible-2026-10-27.csv", "rows": 128}
    assert (await api.post("/api/v2/access/exports", json=note, headers=bearer(ae))).status_code == 204
    await api.put(f"/api/v2/access/people/{marketer}", json={"capability": "export_data", "allowed": False}, headers=bearer(admin))
    assert (await api.post("/api/v2/access/exports", json=note, headers=bearer(token_for(marketer, "marketing")))).status_code == 403
    assert (await api.post("/api/v2/accounts/export", json={"ids": []}, headers=bearer(token_for(marketer, "marketing")))).status_code == 403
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


async def test_agency_accounts_are_tracked_but_never_sign_in(api, db_session):
    from app.core.dependencies import get_current_user
    from app.core.exceptions import UnauthorizedError
    from starlette.requests import Request

    agency_id = await make_user(db_session, role="agency")
    token = token_for(agency_id, "agency")
    assert (await api.get("/api/v2/me", headers=bearer(token))).status_code == 401
    request = Request({"type": "http", "method": "GET", "path": "/api/v1/auth/me", "query_string": b"", "headers": []})
    with pytest.raises(UnauthorizedError):
        await get_current_user(request, db_session, f"Bearer {token}")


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


async def test_an_admin_can_be_given_the_job_of_reviewing_and_nothing_else(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    riley = await make_user(db_session, role="admin", name="Riley")
    person = f"/api/v2/access/people/{riley}"
    assert (await api.put(person, json={"capability": "manage_users", "allowed": True}, headers=bearer(admin))).status_code == 422
    assert (await api.put(person, json={"capability": "review_sales_sourcing", "allowed": False}, headers=bearer(admin))).status_code == 422

    assert (await api.put(person, json={"capability": "review_sales_sourcing", "allowed": True}, headers=bearer(admin))).status_code == 200
    me = (await api.get("/api/v2/me", headers=bearer(token_for(riley, "admin")))).json()
    assert me["personal_capabilities"] == ["review_sales_sourcing"]
    assert "manage_users" in me["capabilities"]  # still an admin, with everything

    assert (await api.put(person, json={"capability": "review_sales_sourcing", "allowed": None}, headers=bearer(admin))).status_code == 200
    assert (await api.get("/api/v2/me", headers=bearer(token_for(riley, "admin")))).json()["personal_capabilities"] == []
