"""Per-user preferences: saved once, back on any device, private to their owner."""
from __future__ import annotations

from tests.gtm.factories import bearer, make_user, token_for


async def test_preferences_round_trip_per_person(api, db_session):
    me = await make_user(db_session, role="sdr")
    teammate = await make_user(db_session, role="sdr")
    view = {"columns": ["name", "account", "email"], "density": "compact"}

    assert (await api.get("/api/v2/me/preferences/prospects.list", headers=bearer(token_for(me, "sdr")))).json() == {
        "key": "prospects.list",
        "value": None,
    }
    saved = await api.put("/api/v2/me/preferences/prospects.list", json={"value": view}, headers=bearer(token_for(me, "sdr")))
    assert saved.status_code == 200
    mine = await api.get("/api/v2/me/preferences/prospects.list", headers=bearer(token_for(me, "sdr")))
    theirs = await api.get("/api/v2/me/preferences/prospects.list", headers=bearer(token_for(teammate, "sdr")))
    assert mine.json()["value"] == view and theirs.json()["value"] is None


async def test_preference_keys_and_sizes_are_checked(api, db_session):
    me = await make_user(db_session)
    headers = bearer(token_for(me))

    assert (await api.put("/api/v2/me/preferences/Bad Key", json={"value": 1}, headers=headers)).status_code == 422
    too_big = await api.put("/api/v2/me/preferences/prospects.list", json={"value": "x" * 40_000}, headers=headers)
    assert too_big.status_code == 422
