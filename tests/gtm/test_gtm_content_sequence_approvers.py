"""Content sequences: an optional second approver (the approver first, then the second), an approver that is a role, and that nothing is seeded."""
from __future__ import annotations

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_content_sequences import BASE, MARKETING, STEPS, _marketer

SETTINGS = "/api/v2/content-pieces/settings"


async def test_a_second_approver_approves_after_the_first_and_nobody_else_can_jump_the_queue(api, db_session):
    _, mine = await _marketer(db_session)
    first, first_h = await _marketer(db_session, "marketing_head")
    second, second_h = await _marketer(db_session, "marketing_head")
    sid = (await api.post(BASE, headers=mine, json={"name": "Weekly", "start_date": "2026-11-16", "approver_id": str(first), "second_approver_id": str(second)})).json()["id"]
    await api.put(f"{BASE}/{sid}/steps", headers=mine, json=STEPS)
    assert (await api.post(f"{BASE}/{sid}/submit", headers=mine)).json()["status"] == "awaiting_approval"
    assert (await api.post(f"{BASE}/{sid}/approve", headers=second_h)).status_code == 403  # not their turn yet
    halfway = (await api.post(f"{BASE}/{sid}/approve", headers=first_h)).json()
    assert (halfway["status"], halfway["approval_stage"], halfway["approved_at"]) == ("awaiting_approval", 1, None)
    assert halfway["second_approver"]["id"] == str(second)
    assert (await api.post(f"{BASE}/{sid}/approve", headers=first_h)).status_code == 403  # the first cannot also do the second
    done = (await api.post(f"{BASE}/{sid}/approve", headers=second_h)).json()
    assert (done["status"], done["approval_stage"]) == ("approved", 0) and done["approved_at"]

    changed = (await api.patch(f"{BASE}/{sid}", headers=mine, json={"name": "Weekly posts"})).json()  # a change asks for both again
    assert (changed["status"], changed["approval_stage"]) == ("awaiting_approval", 0)
    assert (await api.post(f"{BASE}/{sid}/approve", headers=second_h)).status_code == 403


async def test_a_send_back_by_the_second_approver_starts_both_approvals_again_and_the_owner_cannot_approve_their_own(api, db_session):
    owner, mine = await _marketer(db_session)
    first, first_h = await _marketer(db_session, "marketing_head")
    second, second_h = await _marketer(db_session, "marketing_head")
    sid = (await api.post(BASE, headers=mine, json={"name": "Weekly", "start_date": "2026-11-16", "approver_id": str(first), "second_approver_id": str(second)})).json()["id"]
    await api.put(f"{BASE}/{sid}/steps", headers=mine, json=STEPS)
    await api.post(f"{BASE}/{sid}/submit", headers=mine)
    await api.post(f"{BASE}/{sid}/approve", headers=first_h)
    back = await api.post(f"{BASE}/{sid}/send-back", headers=second_h, json={"note": "Change the first post"})
    assert (back.json()["status"], back.json()["approval_stage"]) == ("draft", 0)
    await api.post(f"{BASE}/{sid}/submit", headers=mine)
    assert (await api.post(f"{BASE}/{sid}/approve", headers=second_h)).status_code == 403  # back at the first approver
    # an owner who is also the approver is stopped, as before; an admin may
    admin = await make_user(db_session, role="admin")
    admin_h = {**bearer(token_for(admin, "admin")), **MARKETING}
    own = (await api.post(BASE, headers=mine, json={"name": "Own", "start_date": "2026-11-16", "approver_id": str(owner)})).json()["id"]
    await api.put(f"{BASE}/{own}/steps", headers=mine, json=STEPS)
    await api.post(f"{BASE}/{own}/submit", headers=mine)
    assert (await api.post(f"{BASE}/{own}/approve", headers=mine)).status_code in (403, 409)
    assert (await api.post(f"{BASE}/{own}/approve", headers=admin_h)).json()["status"] == "approved"


async def test_the_two_approvers_must_be_two_people_and_nobody_is_seeded(api, db_session):
    _, mine = await _marketer(db_session)
    first, _ = await _marketer(db_session, "marketing_head")
    fresh = (await api.post(BASE, headers=mine, json={"name": "Bare", "start_date": "2026-11-16"})).json()
    assert (fresh["approver"], fresh["second_approver"], fresh["approver_role"], fresh["approval_stage"]) == (None, None, None, 0)
    sid = (await api.post(BASE, headers=mine, json={"name": "Twice", "start_date": "2026-11-16", "approver_id": str(first), "second_approver_id": str(first)})).json()["id"]
    await api.put(f"{BASE}/{sid}/steps", headers=mine, json=STEPS)
    assert (await api.post(f"{BASE}/{sid}/submit", headers=mine)).status_code == 422


async def test_an_approver_can_be_a_role_resolved_when_it_is_sent_and_a_role_nobody_holds_stops_with_plain_words(api, db_session):
    _, mine = await _marketer(db_session)
    holder, holder_h = await _marketer(db_session, "marketing_head")
    admin = await make_user(db_session, role="admin")
    admin_h = {**bearer(token_for(admin, "admin")), **MARKETING}
    sid = (await api.post(BASE, headers=mine, json={"name": "Roles", "start_date": "2026-11-16", "approver_role": "product"})).json()["id"]
    await api.put(f"{BASE}/{sid}/steps", headers=mine, json=STEPS)
    stuck = await api.post(f"{BASE}/{sid}/submit", headers=mine)
    assert stuck.status_code == 422 and "nobody is named" in stuck.text and "Approval settings" in stuck.text
    assert (await api.put(SETTINGS, headers=admin_h, json={"role_holders": {"product": str(holder)}})).status_code == 200
    sent = (await api.post(f"{BASE}/{sid}/submit", headers=mine)).json()
    assert (sent["approver_role"], sent["approver"]["id"], sent["status"]) == ("product", str(holder), "awaiting_approval")
    assert (await api.post(f"{BASE}/{sid}/approve", headers=holder_h)).json()["status"] == "approved"
    named = (await api.patch(f"{BASE}/{sid}", headers=mine, json={"approver_id": str(holder)})).json()  # naming a person clears the role
    assert (named["approver_role"], named["approver"]["id"]) == (None, str(holder))


async def test_nobody_outside_marketing_can_set_an_approver_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    first, _ = await _marketer(db_session, "marketing_head")
    sid = (await api.post(BASE, headers=mine, json={"name": "Leak", "start_date": "2026-11-16", "approver_id": str(first)})).json()["id"]
    body = {"approver_id": str(first), "second_approver_id": str(first), "approver_role": "product"}
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.patch(f"{BASE}/{sid}", headers=headers, json=body)).status_code == 403
            assert (await api.post(BASE, headers=headers, json={"name": "x", "start_date": "2026-11-16", **body})).status_code == 403
    assert (await api.get(f"{BASE}/{sid}", headers=mine)).json()["approver"]["id"] == str(first)
