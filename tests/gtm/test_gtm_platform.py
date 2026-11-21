"""gtm platform: authentication, capabilities, feature flags, errors and the audit trigger."""
from __future__ import annotations

import pytest

import uuid
from datetime import timedelta

from fastapi import FastAPI, Query
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from gtm.platform import errors
from gtm.platform.audit import bind_actor
from gtm.platform.auth import CurrentActor
from gtm.platform.identity import CAPABILITIES
from tests.gtm.factories import bearer, make_user, token_for

PROBLEM_JSON = "application/problem+json"


async def test_me_requires_a_token(api):
    response = await api.get("/api/v2/me")

    assert response.status_code == 401
    assert response.headers["content-type"].startswith(PROBLEM_JSON)
    assert response.json()["title"] == "Not signed in"


async def test_me_rejects_a_token_signed_with_another_secret(api, db_session):
    user_id = await make_user(db_session)

    response = await api.get("/api/v2/me", headers=bearer(token_for(user_id, secret="a-different-secret-that-is-long-enough-for-hs256")))

    assert response.status_code == 401


async def test_me_rejects_an_expired_token(api, db_session):
    user_id = await make_user(db_session)

    token = token_for(user_id, expires_in=timedelta(seconds=-5))
    response = await api.get("/api/v2/me", headers=bearer(token))

    assert response.status_code == 401


async def test_me_rejects_a_deactivated_user(api, db_session):
    user_id = await make_user(db_session, is_active=False)

    response = await api.get("/api/v2/me", headers=bearer(token_for(user_id)))

    assert response.status_code == 401


async def test_me_returns_identity_role_capabilities_and_flags(api, db_session):
    user_id = await make_user(db_session, role="ae", name="Avery AE")
    await db_session.execute(
        text(
            "INSERT INTO workspace_settings (id, role_permissions) VALUES (1, CAST(:perms AS json)) "
            "ON CONFLICT (id) DO UPDATE SET role_permissions = EXCLUDED.role_permissions"
        ),
        {"perms": '{"ae": {"prospect_migration": false, "run_pre_meeting_intel": true}}'},
    )
    await db_session.execute(text("UPDATE feature_flags SET roles = '{ae}' WHERE key = 'accounts_v2'"))

    response = await api.get("/api/v2/me", headers=bearer(token_for(user_id)))

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Avery AE"
    assert body["role"] == "ae"
    assert body["is_admin"] is False
    # Configured overrides win; unset keys keep the role default (an AE exports lists and captures event leads at the booth).
    assert body["capabilities"] == ["export_data", "run_pre_meeting_intel", "work_event_leads"]
    assert body["flags"] == ["accounts_v2"]


async def test_admins_get_every_capability(api, db_session):
    user_id = await make_user(db_session, role="admin")

    body = (await api.get("/api/v2/me", headers=bearer(token_for(user_id, "admin")))).json()

    assert body["is_admin"] is True
    # Admins hold every capability EXCEPT marketing_admin, which is the CEO's by role and anyone else's only by a personal grant.
    assert "marketing_admin" not in body["capabilities"] and "tier1_approve" not in body["capabilities"]
    assert set(body["capabilities"]) == set(CAPABILITIES) - {"marketing_admin", "tier1_approve"}


async def test_unknown_roles_get_no_capabilities(api, db_session):
    user_id = await make_user(db_session, role="")

    body = (await api.get("/api/v2/me", headers=bearer(token_for(user_id, "")))).json()

    assert body["capabilities"] == []


async def test_feature_flags_can_target_a_single_user(api, db_session):
    pilot = await make_user(db_session)
    other = await make_user(db_session)
    await db_session.execute(
        text("UPDATE feature_flags SET user_ids = ARRAY[CAST(:id AS uuid)] WHERE key = 'accounts_v2'"),
        {"id": str(pilot)},
    )

    pilot_flags = (await api.get("/api/v2/me", headers=bearer(token_for(pilot)))).json()["flags"]
    other_flags = (await api.get("/api/v2/me", headers=bearer(token_for(other)))).json()["flags"]

    assert pilot_flags == ["accounts_v2"]
    assert other_flags == []


async def test_view_as_can_read(api, db_session):
    admin = await make_user(db_session, role="admin")
    rep = await make_user(db_session, role="sdr")

    response = await api.get("/api/v2/me", headers=bearer(token_for(rep, "sdr", impersonated_by=admin)))

    assert response.status_code == 200
    assert response.json()["impersonated_by"] == str(admin)


@pytest.mark.fresh_app
async def test_view_as_is_read_only(gtm_app, db_session):
    admin = await make_user(db_session, role="admin")
    rep = await make_user(db_session, role="sdr")

    @gtm_app.post("/api/v2/_probe")
    async def probe(actor: CurrentActor) -> dict[str, str]:
        return {"actor": str(actor.user_id)}

    async with AsyncClient(transport=ASGITransport(app=gtm_app), base_url="http://test") as client:
        own = await client.post("/api/v2/_probe", headers=bearer(token_for(rep, "sdr")))
        viewed_as = await client.post(
            "/api/v2/_probe", headers=bearer(token_for(rep, "sdr", impersonated_by=admin))
        )

    assert own.status_code == 200
    assert viewed_as.status_code == 403


async def test_view_as_ends_when_the_admin_is_no_longer_admin(api, db_session):
    admin = await make_user(db_session, role="ae")
    rep = await make_user(db_session, role="sdr")

    response = await api.get("/api/v2/me", headers=bearer(token_for(rep, "sdr", impersonated_by=admin)))

    assert response.status_code == 401


@pytest.mark.fresh_app
async def test_v2_validation_errors_are_problem_details(gtm_app):
    @gtm_app.get("/api/v2/_typed")
    async def typed(n: int = Query()) -> dict[str, int]:
        return {"n": n}

    async with AsyncClient(transport=ASGITransport(app=gtm_app), base_url="http://test") as client:
        response = await client.get("/api/v2/_typed", params={"n": "not-a-number"})

    assert response.status_code == 422
    assert response.headers["content-type"].startswith(PROBLEM_JSON)
    assert response.json()["errors"][0]["loc"] == ["query", "n"]


async def test_legacy_validation_errors_keep_fastapis_shape():
    app = FastAPI()
    errors.install(app)

    @app.get("/api/v1/_typed")
    async def typed(n: int = Query()) -> dict[str, int]:
        return {"n": n}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/_typed", params={"n": "x"})

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/json"
    assert isinstance(response.json()["detail"], list)


async def test_audit_trigger_records_changed_fields_and_the_actor(db_session):
    actor_id = await make_user(db_session)
    await db_session.execute(
        text("CREATE TEMP TABLE audited (id uuid PRIMARY KEY, name text, note text, version int NOT NULL DEFAULT 1)")
    )
    await db_session.execute(
        text(
            "CREATE TRIGGER audited_audit AFTER INSERT OR UPDATE OR DELETE ON audited "
            "FOR EACH ROW EXECUTE FUNCTION gtm_audit_row('version')"
        )
    )
    await db_session.execute(
        text("CREATE TRIGGER audited_version BEFORE UPDATE ON audited FOR EACH ROW EXECUTE FUNCTION gtm_bump_version()")
    )
    row_id = uuid.uuid4()
    await db_session.execute(text("INSERT INTO audited (id, name, note) VALUES (:id, 'Acme', 'x')"), {"id": row_id})

    await bind_actor(db_session, actor_id)
    await db_session.execute(text("UPDATE audited SET name = 'Acme Corp' WHERE id = :id"), {"id": row_id})
    await db_session.execute(text("UPDATE audited SET name = 'Acme Corp' WHERE id = :id"), {"id": row_id})

    version = await db_session.scalar(text("SELECT version FROM audited WHERE id = :id"), {"id": row_id})
    rows = (
        await db_session.execute(
            text("SELECT action, changes, actor_id FROM audit_log WHERE row_id = :id ORDER BY id"), {"id": row_id}
        )
    ).all()

    # The second, unchanged update neither bumps the version nor writes history.
    assert version == 2
    assert [row.action for row in rows] == ["insert", "update"]
    assert rows[1].changes == {"name": {"from": "Acme", "to": "Acme Corp"}}
    assert rows[1].actor_id == actor_id
