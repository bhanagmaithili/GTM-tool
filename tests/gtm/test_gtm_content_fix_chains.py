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
    assert (await api.post(BY_LINK, headers=last_h, json={"token": old})).status_code == 409  # not even the next approver can use the link made for step one
    assert (await api.get(f"{PIECES}/{pid}", headers=mine)).json()["status"] == "in_review"
    fresh = (await api.post(f"{PIECES}/{pid}/approval-link", headers=mine)).json()["url"].split("approve=")[1]
    done = await api.post(BY_LINK, headers=last_h, json={"token": fresh})
    assert done.status_code == 200 and done.json()["status"] == "approved"  # a link made for the current step works
