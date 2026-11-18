"""Gap 3: the byline of a founder post can be set from the piece drawer, which uses the existing PATCH route. Only the author or an admin may; nobody else, and no other workspace, can."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
PIECES = "/api/v2/content-pieces"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), **MARKETING}


async def _piece(api, headers) -> str:
    return (await api.post(PIECES, headers=headers, json={"title": "Why we built Beacon", "kind": "founder_post", "body": "x"})).json()["id"]


async def test_the_author_sets_who_the_post_is_for_and_the_piece_shows_it(api, db_session):
    _, mine = await _marketer(db_session)
    founder, _ = await _marketer(db_session, "marketing_head")
    pid = await _piece(api, mine)
    seen = (await api.patch(f"{PIECES}/{pid}", headers=mine, json={"byline_id": str(founder)})).json()
    assert seen["byline"]["id"] == str(founder) and seen["can_edit"] is True
    assert (await api.get(f"{PIECES}/{pid}", headers=mine)).json()["byline"]["id"] == str(founder)


async def test_an_admin_may_set_it_but_another_marketer_may_not(api, db_session):
    _, mine = await _marketer(db_session)
    _, other = await _marketer(db_session)
    _, admin = await _admin(db_session)
    founder, _ = await _marketer(db_session, "marketing_head")
    pid = await _piece(api, mine)
    refused = await api.patch(f"{PIECES}/{pid}", headers=other, json={"byline_id": str(founder)})
    assert refused.status_code == 403
    assert (await api.get(f"{PIECES}/{pid}", headers=other)).json()["can_edit"] is False  # the drawer shows it read-only
    assert (await api.patch(f"{PIECES}/{pid}", headers=admin, json={"byline_id": str(founder)})).json()["byline"]["id"] == str(founder)


async def test_ae_sdr_partnerships_and_viewer_cannot_set_it_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    pid = await _piece(api, mine)
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in ({}, MARKETING, {workspace.HEADER: "partner"}):
            auth = {**bearer(token_for(user, role)), **headers}
            assert (await api.patch(f"{PIECES}/{pid}", headers=auth, json={"byline_id": str(user)})).status_code == 403, (role, headers)
    assert (await api.get(f"{PIECES}/{pid}", headers=mine)).json()["byline"] is None
