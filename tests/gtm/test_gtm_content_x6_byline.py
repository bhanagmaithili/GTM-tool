"""X-6 (d): a founder or leader post names who it is written for, and that person is its byline approval step."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
PIECES, SETTINGS = "/api/v2/content-pieces", "/api/v2/content-pieces/settings"
APPLY = f"{SETTINGS}/suggested-chains/apply"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), **MARKETING}


async def test_a_founder_post_goes_to_the_person_it_is_for_after_the_writers_check(api, db_session):
    _, admin = await _admin(db_session)
    author, mine = await _marketer(db_session)
    founder, founder_h = await _marketer(db_session, "marketing_head")
    await api.put(SETTINGS, headers=admin, json={"chains": {"founder_post": [{"label": "Writer check", "role": "author"}, {"label": "Byline check", "role": "byline"}]}})
    pid = (await api.post(PIECES, headers=mine, json={"title": "Why we built Beacon", "kind": "founder_post", "body": "x", "byline_id": str(founder)})).json()
    assert pid["byline"]["id"] == str(founder)
    sent = (await api.post(f"{PIECES}/{pid['id']}/submit", headers=mine)).json()
    assert [c["label"] for c in sent["chain"]] == ["Writer check", "Byline check"] and sent["approver"]["id"] == str(author)  # the writer's own check first
    step = (await api.post(f"{PIECES}/{pid['id']}/approve", headers=mine)).json()
    assert step["status"] == "in_review" and step["approver"]["id"] == str(founder)
    assert (await api.post(f"{PIECES}/{pid['id']}/approve", headers=founder_h)).json()["status"] == "approved"


async def test_a_founder_post_with_nobody_named_stops_with_a_plain_message(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    await api.put(SETTINGS, headers=admin, json={"chains": {"founder_post": [{"label": "Byline check", "role": "byline"}]}})
    pid = (await api.post(PIECES, headers=mine, json={"title": "Post", "kind": "founder_post", "body": "x"})).json()["id"]
    sent = await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    assert sent.status_code == 422 and "person it is written for" in sent.text


async def test_the_byline_can_be_changed_on_a_draft_and_must_be_an_active_teammate(api, db_session):
    _, mine = await _marketer(db_session)
    who, _ = await _marketer(db_session)
    pid = (await api.post(PIECES, headers=mine, json={"title": "Post", "kind": "founder_post", "body": "x"})).json()["id"]
    assert (await api.patch(f"{PIECES}/{pid}", headers=mine, json={"byline_id": str(who)})).json()["byline"]["id"] == str(who)
    assert (await api.patch(f"{PIECES}/{pid}", headers=mine, json={"byline_id": None})).json()["byline"] is None
    assert (await api.patch(f"{PIECES}/{pid}", headers=mine, json={"byline_id": "00000000-0000-0000-0000-000000000001"})).status_code == 422
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :id"), {"id": who})
    assert (await api.patch(f"{PIECES}/{pid}", headers=mine, json={"byline_id": str(who)})).status_code == 422


async def test_suggested_chains_give_a_founder_post_the_writer_check_then_the_byline(api, db_session):
    _, admin = await _admin(db_session)
    head, _ = await _marketer(db_session, "marketing_head")
    await api.post(APPLY, headers=admin, json={"head": str(head)})
    steps = (await api.get(SETTINGS, headers=admin)).json()["chains"]["founder_post"]
    assert [(s["label"], s["role"]) for s in steps] == [("Writer check", "author"), ("Byline check", "byline")]


async def test_ae_sdr_partnerships_and_viewer_cannot_set_a_byline(api, db_session):
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in ({}, MARKETING, {workspace.HEADER: "partner"}):
            auth = {**bearer(token_for(user, role)), **headers}
            assert (await api.post(PIECES, headers=auth, json={"title": "Post", "kind": "founder_post", "byline_id": str(user)})).status_code == 403, (role, headers)
