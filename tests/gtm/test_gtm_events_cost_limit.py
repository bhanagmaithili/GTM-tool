"""F5: the cost-per-meeting limit in Settings > Events: saved with its currency, cleared by an empty amount, never required, admins only."""

from __future__ import annotations

from tests.gtm.factories import bearer, make_user, token_for


async def heads(db_session):
    admin, marketing = await make_user(db_session, role="admin"), await make_user(db_session, role="marketing")
    await db_session.commit()
    return bearer(token_for(admin, role="admin")), bearer(token_for(marketing, role="marketing"))


async def test_the_limit_is_unset_by_default_saved_with_its_currency_and_cleared_by_an_empty_amount(api, db_session):
    admin, _ = await heads(db_session)
    start = (await api.get("/api/v2/events/config", headers=admin)).json()
    assert start["cost_per_meeting_limit"] == {"amount": None, "currency": None}  # not set: the cost gate says so
    saved = await api.put(
        "/api/v2/events/config", json={"cost_per_meeting_limit": {"amount": 1500, "currency": "gbp"}}, headers=admin
    )
    assert saved.status_code == 200, saved.text
    assert (
        float(saved.json()["cost_per_meeting_limit"]["amount"]) == 1500.0
        and saved.json()["cost_per_meeting_limit"]["currency"] == "GBP"
    )
    other = await api.put(
        "/api/v2/events/config", json={"tasks_enabled": False}, headers=admin
    )  # a save that does not send the limit leaves it
    assert float(other.json()["cost_per_meeting_limit"]["amount"]) == 1500.0
    cleared = await api.put("/api/v2/events/config", json={"cost_per_meeting_limit": {"amount": None}}, headers=admin)
    assert cleared.json()["cost_per_meeting_limit"] == {"amount": None, "currency": None}


async def test_a_limit_must_be_above_zero_with_a_three_letter_currency_and_only_admins_set_it(api, db_session):
    admin, marketing = await heads(db_session)
    zero = await api.put(
        "/api/v2/events/config", json={"cost_per_meeting_limit": {"amount": 0, "currency": "USD"}}, headers=admin
    )
    assert zero.status_code == 422 and "more than zero" in zero.text
    bad = await api.put(
        "/api/v2/events/config", json={"cost_per_meeting_limit": {"amount": 100, "currency": "US1"}}, headers=admin
    )
    assert bad.status_code == 422
    assert (
        await api.put(
            "/api/v2/events/config",
            json={"cost_per_meeting_limit": {"amount": 100, "currency": "USD"}},
            headers=marketing,
        )
    ).status_code == 403
