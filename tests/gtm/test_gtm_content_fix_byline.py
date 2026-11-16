"""Cross-review #13 (CRM Agent, 17 Nov): a founder who wrote their own post is not its byline approver; the next step approves."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
PIECES, SETTINGS = "/api/v2/content-pieces", "/api/v2/content-pieces/settings"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), **MARKETING}


async def _founder_chain(api, admin, steps):
    assert (await api.put(SETTINGS, headers=admin, json={"chains": {"founder_post": steps}})).status_code == 200


async def test_a_founder_who_wrote_their_own_post_is_not_its_byline_approver(api, db_session):
    _, admin = await _admin(db_session)
    founder, founder_h = await _marketer(db_session)  # the founder drafts their own post
    raghav, raghav_h = await _marketer(db_session, "marketing_head")
    await _founder_chain(api, admin, [{"label": "Byline check", "role": "byline"}, {"label": "Final", "approver_id": str(raghav)}])
    made = (await api.post(PIECES, headers=founder_h, json={"title": "Why I started Beacon", "kind": "founder_post", "body": "x", "byline_id": str(founder)})).json()
    sent = (await api.post(f"{PIECES}/{made['id']}/submit", headers=founder_h)).json()
    assert [c["label"] for c in sent["chain"]] == ["Final"] and sent["approver"]["id"] == str(raghav)  # the byline step fell away: the next step approves
    assert (await api.post(f"{PIECES}/{made['id']}/approve", headers=founder_h)).status_code in (403, 409)  # nobody approves their own piece
    assert (await api.post(f"{PIECES}/{made['id']}/approve", headers=raghav_h)).json()["status"] == "approved"


async def test_a_byline_who_is_not_the_author_keeps_their_step(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    founder, _ = await _marketer(db_session)
    raghav, _ = await _marketer(db_session, "marketing_head")
    await _founder_chain(api, admin, [{"label": "Byline check", "role": "byline"}, {"label": "Final", "approver_id": str(raghav)}])
    made = (await api.post(PIECES, headers=mine, json={"title": "Why we built it", "kind": "founder_post", "body": "x", "byline_id": str(founder)})).json()
    sent = (await api.post(f"{PIECES}/{made['id']}/submit", headers=mine)).json()
    assert [c["label"] for c in sent["chain"]] == ["Byline check", "Final"] and sent["approver"]["id"] == str(founder)


async def test_when_dropping_the_byline_step_leaves_nobody_else_the_piece_does_not_go_for_review(api, db_session):
    _, admin = await _admin(db_session)
    founder, founder_h = await _marketer(db_session)
    await _founder_chain(api, admin, [{"label": "Writer check", "role": "author"}, {"label": "Byline check", "role": "byline"}])
    made = (await api.post(PIECES, headers=founder_h, json={"title": "My own post", "kind": "founder_post", "body": "x", "byline_id": str(founder)})).json()
    stopped = await api.post(f"{PIECES}/{made['id']}/submit", headers=founder_h)
    assert stopped.status_code == 422 and "wrote it themselves" in stopped.text  # a plain message, never a piece approved by its own writer
    assert (await api.get(f"{PIECES}/{made['id']}", headers=founder_h)).json()["status"] == "draft"
