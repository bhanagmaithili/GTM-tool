"""Cross-review fixes (Sourcing, 17 Nov): an approval link is for one step of one stage; the chain cannot be skipped or rerouted; stand-ins and holders must be active Marketing people."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
PIECES, SETTINGS, BY_LINK = "/api/v2/content-pieces", "/api/v2/content-pieces/settings", "/api/v2/content-pieces/approve-by-link"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), **MARKETING}


async def _draft(api, mine, kind="page", **extra):
    made = await api.post(PIECES, headers=mine, json={"title": "Pillar page", "kind": kind, "body": "Draft.", **extra})
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def test_an_old_approval_link_cannot_approve_a_later_step(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    first, first_h = await _marketer(db_session)
    last, last_h = await _marketer(db_session, "marketing_head")
    assert (await api.put(SETTINGS, headers=admin, json={"email_link_approval": True})).status_code == 200
    assert (await api.put(SETTINGS, headers=admin, json={"chains": {"page": [{"label": "Check", "approver_id": str(first)}, {"label": "Final", "approver_id": str(last)}]}})).status_code == 200
    pid = await _draft(api, mine)
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    old = (await api.post(f"{PIECES}/{pid}/approval-link", headers=mine)).json()["url"].split("approve=")[1]
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=first_h)).json()["approver"]["id"] == str(last)  # step one done in the app
    assert (await api.post(BY_LINK, headers=first_h, json={"token": old})).status_code in (403, 409)  # the first approver's old link opens nothing now
    assert (await api.post(BY_LINK, headers=last_h, json={"token": old})).status_code in (403, 409)  # not even the next approver can use the link made for step one (it names the first approver: 403)
    assert (await api.get(f"{PIECES}/{pid}", headers=mine)).json()["status"] == "in_review"
    fresh = (await api.post(f"{PIECES}/{pid}/approval-link", headers=mine)).json()["url"].split("approve=")[1]
    done = await api.post(BY_LINK, headers=last_h, json={"token": fresh})
    assert done.status_code == 200 and done.json()["status"] == "approved"  # a link made for the current step works


async def test_a_second_stage_needs_a_first_stage_and_a_piece_never_falls_back_to_one_approver(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    first, first_h = await _marketer(db_session)
    last, last_h = await _marketer(db_session, "marketing_head")
    only_second = await api.put(SETTINGS, headers=admin, json={"chains": {"video": [{"label": "File check", "approver_id": str(last), "stage": 2}]}})
    assert only_second.status_code == 422  # stage 2 without stage 1
    both = [{"label": "Script check", "approver_id": str(first), "stage": 1}, {"label": "File check", "approver_id": str(last), "stage": 2}]
    assert (await api.put(SETTINGS, headers=admin, json={"chains": {"video": both}})).status_code == 200
    pid = await _draft(api, mine, "video")
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    back = (await api.post(f"{PIECES}/{pid}/approve", headers=first_h)).json()
    assert back["status"] == "draft"  # stage one done: back to its author for the final file
    assert (await api.patch(f"{PIECES}/{pid}", headers=mine, json={"kind": "page"})).status_code == 409  # its kind cannot change after stage one
    assert (await api.put(SETTINGS, headers=admin, json={"chains": {"video": [both[0]]}})).status_code == 200  # an admin later removes the second stage's steps
    assert (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).status_code == 422  # no steps for this stage: it does not become a single author-chosen approval


async def test_a_deactivated_holder_is_nobody_and_a_stand_in_must_work_in_marketing(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    holder, _ = await _marketer(db_session)
    assert (await api.put(SETTINGS, headers=admin, json={"role_holders": {"product": str(holder)}, "chains": {"page": [{"label": "Product check", "role": "product"}]}})).status_code == 200
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :id"), {"id": holder})
    pid = await _draft(api, mine)
    sent = await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    assert sent.status_code == 422  # never routed to someone who left
    sales = await make_user(db_session, role="ae")
    away, _ = await _marketer(db_session)
    bad = await api.put(SETTINGS, headers=admin, json={"delegate": {"from_id": str(away), "to_id": str(sales), "kinds": ["page"], "away": True}})
    assert bad.status_code == 422  # a Sales user cannot open Review and send
