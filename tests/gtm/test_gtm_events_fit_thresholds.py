"""The event fit thresholds in Settings > Events: defaults 15 / 3 / 8 / 1, whole numbers of zero or more, Go small never above Go, admins only; a save that does not send them leaves them."""

from __future__ import annotations

from tests.gtm.factories import bearer, make_user, token_for


async def _admin(db_session):
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    return bearer(token_for(admin, role="admin"))


async def test_the_defaults_are_15_3_8_1_and_a_change_is_kept_while_other_saves_leave_it(api, db_session):
    head = await _admin(db_session)
    start = (await api.get("/api/v2/events/config", headers=head)).json()
    assert (start["fit_go_icp"], start["fit_go_tier1"], start["fit_small_icp"], start["fit_small_tier1"]) == (
        15,
        3,
        8,
        1,
    )
    saved = await api.put("/api/v2/events/config", json={"fit_go_icp": 12, "fit_small_icp": 6}, headers=head)
    assert saved.status_code == 200, saved.text
    assert (
        saved.json()["fit_go_icp"],
        saved.json()["fit_go_tier1"],
        saved.json()["fit_small_icp"],
        saved.json()["fit_small_tier1"],
    ) == (12, 3, 6, 1)
    other = await api.put("/api/v2/events/config", json={"tasks_enabled": False}, headers=head)
    assert (other.json()["fit_go_icp"], other.json()["fit_small_icp"]) == (
        12,
        6,
    )  # a save that does not send them leaves them


async def test_go_small_may_not_ask_for_more_than_go_and_numbers_must_be_whole_and_not_negative(api, db_session):
    head = await _admin(db_session)
    over = await api.put("/api/v2/events/config", json={"fit_small_icp": 20}, headers=head)
    assert over.status_code == 422 and "Go small" in over.text
    over_tier = await api.put("/api/v2/events/config", json={"fit_go_tier1": 0}, headers=head)  # Go 0 < Go small 1
    assert over_tier.status_code == 422
    assert (await api.put("/api/v2/events/config", json={"fit_go_icp": -1}, headers=head)).status_code == 422
    assert (await api.put("/api/v2/events/config", json={"fit_go_icp": 1.5}, headers=head)).status_code == 422
    both = await api.put(
        "/api/v2/events/config", json={"fit_go_tier1": 0, "fit_small_tier1": 0}, headers=head
    )  # lowering both together is fine
    assert both.status_code == 200 and both.json()["fit_small_tier1"] == 0


async def test_only_an_admin_sets_them(api, db_session):
    marketing = await make_user(db_session, role="marketing")
    await db_session.commit()
    refused = await api.put(
        "/api/v2/events/config", json={"fit_go_icp": 10}, headers=bearer(token_for(marketing, role="marketing"))
    )
    assert refused.status_code == 403
