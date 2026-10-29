"""Who is in the CRM: active, idle or inactive, from the open app's heartbeat. Only people who manage the team see it."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from gtm.modules.team.presence import beat, state_of
from tests.gtm.factories import bearer, make_user, token_for


def test_the_state_comes_from_when_the_app_was_open_and_when_they_last_did_something():
    now = datetime(2026, 10, 29, 12, tzinfo=UTC)
    m = lambda n: now - timedelta(minutes=n)  # noqa: E731
    assert state_of(None, None, now) == "never"
    assert state_of(m(1), m(2), now) == "active"
    assert state_of(m(1), m(20), now) == "idle"  # the tab is open, nothing done for 20 minutes
    assert state_of(m(1), None, now) == "idle"
    assert state_of(m(10), m(10), now) == "inactive"  # the app was closed


async def test_heartbeats_show_who_is_active_idle_or_inactive_to_admins_only(api, db_session):
    admin, ae, sdr, new = [await make_user(db_session, role=r) for r in ("admin", "ae", "sdr", "sdr")]
    assert (await api.post("/api/v2/me/heartbeat", json={"active": True}, headers=bearer(token_for(ae, "ae")))).status_code == 204
    await api.post("/api/v2/me/heartbeat", json={"active": False}, headers=bearer(token_for(sdr, "sdr")))
    await beat(db_session, admin, True, datetime.now(UTC) - timedelta(hours=3))

    states = {p["user_id"]: p["state"] for p in (await api.get("/api/v2/team/presence", headers=bearer(token_for(admin, "admin")))).json()}
    assert (states[str(ae)], states[str(sdr)], states[str(admin)], states[str(new)]) == ("active", "idle", "inactive", "never")
    assert (await api.get("/api/v2/team/presence", headers=bearer(token_for(ae, "ae")))).status_code == 403

    # A later beat without activity keeps the last time they did something.
    await api.post("/api/v2/me/heartbeat", json={"active": False}, headers=bearer(token_for(ae, "ae")))
    row = next(p for p in (await api.get("/api/v2/team/presence", headers=bearer(token_for(admin, "admin")))).json() if p["user_id"] == str(ae))
    assert row["state"] == "active" and row["last_active_at"] is not None


async def test_viewing_as_someone_never_marks_them_online(api, db_session):
    admin, sdr = await make_user(db_session, role="admin"), await make_user(db_session, role="sdr")
    viewing = bearer(token_for(sdr, "sdr", impersonated_by=admin))
    assert (await api.post("/api/v2/me/heartbeat", json={"active": True}, headers=viewing)).status_code == 403
