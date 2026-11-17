"""X-6 (b): an approval step whose role has nobody behind it shows on the Control panel's "Needs a person" queue, once, and leaves it when someone is named."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from gtm.modules.marketing_plan import unassigned
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

pytestmark = pytest.mark.usefixtures("unseeded_chains")

MARKETING = {workspace.HEADER: "marketing"}
SETTINGS, QUEUE = "/api/v2/content-pieces/settings", "/api/v2/marketing/control/unassigned"


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), **MARKETING}


async def _marketer(session):
    user = await make_user(session, role="marketing")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user


async def _chains(api, admin, **kinds):
    assert (await api.put(SETTINGS, headers=admin, json={"chains": kinds})).status_code == 200


def _chain_rows(rows):
    return [r for r in rows if r.kind == "chain"]


async def test_a_required_role_with_nobody_behind_it_is_listed_once_per_kind_and_role(api, db_session):
    _, admin = await _admin(db_session)
    await _chains(api, admin,
                  comparison_page=[{"label": "Product check", "role": "product"}, {"label": "Again", "role": "product"}],
                  article=[{"label": "Product check", "role": "product"}])  # fmt: skip
    rows = _chain_rows(await unassigned.queue(db_session))
    assert sorted(r.title for r in rows) == ["Article approval: Product check", "Comparison page approval: Product check"]
    assert {(r.role, r.role_label, r.side) for r in rows} == {("product", "the product reviewer", "approver")}
    assert len({r.id for r in rows}) == 2 and rows[0].id == _chain_rows(await unassigned.queue(db_session))[0].id  # the same id every time


async def test_an_optional_step_a_person_step_and_a_derived_role_never_appear(api, db_session):
    _, admin = await _admin(db_session)
    who = await _marketer(db_session)
    await _chains(api, admin, case_study=[{"label": "Client", "role": "client", "optional": True}, {"label": "Owner", "role": "account_owner"}, {"label": "Writer", "role": "author"}, {"label": "Person", "approver_id": str(who)}])
    assert _chain_rows(await unassigned.queue(db_session)) == []


async def test_naming_a_holder_removes_the_row_and_clearing_it_brings_it_back(api, db_session):
    _, admin = await _admin(db_session)
    who = await _marketer(db_session)
    await _chains(api, admin, comparison_page=[{"label": "Product check", "role": "product"}])
    assert len(_chain_rows(await unassigned.queue(db_session))) == 1
    assert (await api.put(SETTINGS, headers=admin, json={"role_holders": {"product": str(who)}})).status_code == 200
    assert _chain_rows(await unassigned.queue(db_session)) == []
    assert (await api.put(SETTINGS, headers=admin, json={"role_holders": {"product": None}})).status_code == 200
    assert len(_chain_rows(await unassigned.queue(db_session))) == 1


async def test_a_holder_who_has_left_counts_as_nobody(api, db_session):
    _, admin = await _admin(db_session)
    who = await _marketer(db_session)
    await _chains(api, admin, comparison_page=[{"label": "Product check", "role": "product"}])
    await api.put(SETTINGS, headers=admin, json={"role_holders": {"product": str(who)}})
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :id"), {"id": who})
    assert len(_chain_rows(await unassigned.queue(db_session))) == 1


async def test_the_endpoint_returns_it_to_a_marketing_admin_and_only_to_them(api, db_session):
    _, admin = await _admin(db_session)
    await _chains(api, admin, comparison_page=[{"label": "Product check", "role": "product"}])
    ceo = await make_user(db_session, role="ceo")
    got = await api.get(QUEUE, headers={**bearer(token_for(ceo, "ceo")), **MARKETING})
    assert got.status_code == 200 and [r["kind"] for r in got.json()] == ["chain"] and got.json()[0]["role"] == "product"
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in ({}, MARKETING, {workspace.HEADER: "partner"}):
            assert (await api.get(QUEUE, headers={**bearer(token_for(user, role)), **headers})).status_code == 403, (role, headers)


async def test_sending_a_piece_still_stops_with_a_plain_message_while_the_role_is_empty(api, db_session):
    _, admin = await _admin(db_session)
    author = await _marketer(db_session)
    mine = {**bearer(token_for(author, "marketing")), **MARKETING}
    await _chains(api, admin, comparison_page=[{"label": "Product check", "role": "product"}])
    made = await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Beacon vs Acme", "kind": "comparison_page", "body": "x"})
    sent = await api.post(f"/api/v2/content-pieces/{made.json()['id']}/submit", headers=mine)
    assert sent.status_code == 422 and "product reviewer" in sent.text
