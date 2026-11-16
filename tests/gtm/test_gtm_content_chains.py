"""Content pieces, Ask 12 and Ask 14: approval chains per kind (a product check before the final approver, the account owner first) and the new kinds (briefing, video, account page)."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
PIECES, SETTINGS = "/api/v2/content-pieces", "/api/v2/content-pieces/settings"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), **MARKETING}


async def _chain(api, admin, kind, steps):
    done = await api.put(SETTINGS, headers=admin, json={"chains": {kind: steps}})
    assert done.status_code == 200, done.text
    return done.json()


async def _draft(api, mine, kind="page", **extra):
    made = await api.post(PIECES, headers=mine, json={"title": "Beacon vs Acme", "kind": kind, "body": "Draft.", **extra})
    assert made.status_code == 201, made.text
    return made.json()["id"]


async def test_a_comparison_page_cannot_reach_the_final_approver_until_the_product_check_approves(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    checker, check_h = await _marketer(db_session)
    raghav, raghav_h = await _marketer(db_session, "marketing_head")
    saved = await _chain(api, admin, "page", [{"label": "Product check", "approver_id": str(checker)}, {"label": "Final approval", "approver_id": str(raghav)}])
    assert [s["label"] for s in saved["chains"]["page"]] == ["Product check", "Final approval"]

    pid = await _draft(api, mine)
    sent = (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).json()
    assert sent["status"] == "in_review" and sent["approver"]["id"] == str(checker)
    assert [(c["label"], c["state"]) for c in sent["chain"]] == [("Product check", "current"), ("Final approval", "waiting")]
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=raghav_h)).status_code == 403  # not their turn yet

    step = (await api.post(f"{PIECES}/{pid}/approve", headers=check_h)).json()
    assert step["status"] == "in_review" and step["approver"]["id"] == str(raghav) and step["owner"]["id"] == str(raghav)
    assert [c["state"] for c in step["chain"]] == ["done", "current"]
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=check_h)).status_code == 403  # the checker cannot also do the last step

    final = (await api.post(f"{PIECES}/{pid}/approve", headers=raghav_h)).json()
    assert final["status"] == "approved" and [c["state"] for c in final["chain"]] == ["done", "done"]
    assert "step_approved" in [e["kind"] for e in final["events"]]


async def test_a_kind_with_no_chain_still_has_one_approval_and_a_send_back_starts_the_chain_again(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    first, first_h = await _marketer(db_session)
    last, last_h = await _marketer(db_session, "marketing_head")
    plain = await _draft(api, mine, "newsletter", approver_id=str(last))
    await api.post(f"{PIECES}/{plain}/submit", headers=mine)
    done = (await api.post(f"{PIECES}/{plain}/approve", headers=last_h)).json()
    assert done["status"] == "approved" and done["chain"] == []

    await _chain(api, admin, "page", [{"label": "Check", "approver_id": str(first)}, {"label": "Final", "approver_id": str(last)}])
    pid = await _draft(api, mine)
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    await api.post(f"{PIECES}/{pid}/approve", headers=first_h)
    back = (await api.post(f"{PIECES}/{pid}/send-back", headers=last_h, json={"body": "Fix the table."})).json()
    assert back["status"] == "sent_back"
    again = (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).json()
    assert again["approver"]["id"] == str(first) and [c["state"] for c in again["chain"]] == ["current", "waiting"]


async def test_a_step_can_go_to_the_account_owner_and_an_author_who_is_an_approver_is_stopped(api, db_session):
    _, admin = await _admin(db_session)
    owner, owner_h = await _marketer(db_session)
    _, mine = await _marketer(db_session)
    me_as_approver, me_h = await _marketer(db_session)
    raghav, _ = await _marketer(db_session, "marketing_head")
    account = await make_account(db_session, name="Encore Co", assigned_to_id=owner)
    ownerless = await make_account(db_session, name="No Owner Co")
    for customer in (account, ownerless):
        await make_deal(db_session, customer, stage="closed_won")  # a piece can only be about a customer
    await _chain(api, admin, "account_page", [{"label": "Account owner", "account_owner": True}, {"label": "Final", "approver_id": str(raghav)}])

    pid = await _draft(api, mine, "account_page")
    needs = await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    assert needs.status_code == 422 and "customer account" in needs.json()["detail"]
    await api.patch(f"{PIECES}/{pid}", headers=mine, json={"account_id": str(ownerless)})
    assert (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).status_code == 422
    await api.patch(f"{PIECES}/{pid}", headers=mine, json={"account_id": str(account)})
    sent = (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).json()
    assert sent["approver"]["id"] == str(owner)
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=owner_h)).json()["approver"]["id"] == str(raghav)

    await _chain(api, admin, "listing", [{"label": "Check", "approver_id": str(me_as_approver)}])
    own = await _draft(api, me_h, "listing")
    blocked = await api.post(f"{PIECES}/{own}/submit", headers=me_h)
    assert blocked.status_code == 409 and "someone else" in blocked.json()["detail"]


async def test_only_an_admin_sets_chains_and_a_chain_is_checked(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    who, _ = await _marketer(db_session)
    assert (await api.put(SETTINGS, headers=mine, json={"chains": {"page": [{"label": "x", "approver_id": str(who)}]}})).status_code == 403
    for bad in ([{"label": "Both", "approver_id": str(who), "account_owner": True}], [{"label": "Neither"}], [{"label": f"s{i}", "approver_id": str(who)} for i in range(6)]):
        assert (await api.put(SETTINGS, headers=admin, json={"chains": {"page": bad}})).status_code == 422
    await _chain(api, admin, "page", [{"label": "Check", "approver_id": str(who)}])
    cleared = await api.put(SETTINGS, headers=admin, json={"chains": {"page": None}})
    assert cleared.status_code == 200 and "page" not in cleared.json()["chains"]


async def test_briefings_videos_and_account_pages_appear_in_review_and_send_and_can_be_marked_as_posted(api, db_session):
    _, mine = await _marketer(db_session)
    approver, approver_h = await _marketer(db_session, "marketing_head")
    ids = {}
    for kind in ("briefing", "video", "account_page"):
        ids[kind] = await _draft(api, mine, kind, approver_id=str(approver))
        assert (await api.post(f"{PIECES}/{ids[kind]}/submit", headers=mine)).status_code == 200
    waiting = (await api.get(f"{PIECES}?scope=approving", headers=approver_h)).json()
    assert {p["kind"] for p in waiting} == {"briefing", "video", "account_page"}
    approved = (await api.post(f"{PIECES}/{ids['video']}/approve", headers=approver_h)).json()
    assert approved["status"] == "approved" and approved["can_post"] is False  # the approver is not its author
    posted = await api.post(f"{PIECES}/{ids['video']}/mark-posted", headers=mine, json={"url": "https://youtube.com/watch?v=abc123"})
    assert posted.status_code == 200 and posted.json()["status"] == "posted"


async def test_nobody_outside_marketing_can_read_or_set_chains(api, db_session):
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), **MARKETING}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.get(SETTINGS, headers=headers)).status_code == 403, role
            assert (await api.put(SETTINGS, headers=headers, json={"chains": {"page": None}})).status_code == 403, role
