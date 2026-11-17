"""CRM Agent decision (17 Nov): an account owner approves their own step through the link with no Marketing access, and sees only that piece."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
PIECES, SETTINGS, PERMS = "/api/v2/content-pieces", "/api/v2/content-pieces/settings", "/api/v2/client-permissions"
VIEW, APPROVE, BACK = f"{PIECES}/link/view", f"{PIECES}/approve-by-link", f"{PIECES}/send-back-by-link"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), **MARKETING}


async def _sales(session):
    """A Sales rep: no Marketing capability and no workspace header."""
    user = await make_user(session, role="ae")
    return user, bearer(token_for(user, "ae"))


async def _piece_waiting_on_the_owner(api, session, mine, account, title):
    made = (await api.post(PIECES, headers=mine, json={"title": title, "kind": "account_page", "body": f"Body of {title}.", "account_id": str(account)})).json()
    perm = (await api.post(PERMS, headers=mine, json={"account_id": str(account), "kind": "logo"})).json()
    await api.patch(f"{PERMS}/{perm['id']}", headers=mine, json={"status": "granted", "granted_by_name": "Jo", "evidence_url": "https://x.example/f"})
    sent = await api.post(f"{PIECES}/{made['id']}/submit", headers=mine)
    assert sent.status_code == 200, sent.text
    link = (await api.post(f"{PIECES}/{made['id']}/approval-link", headers=mine)).json()
    assert link["url"].startswith("/content-approval?approve=")  # a page every signed-in person can open, not the Marketing workspace
    return made["id"], link["url"].split("approve=")[1]


async def _setup(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    raghav, raghav_h = await _marketer(db_session, "marketing_head")
    owner, owner_h = await _sales(db_session)
    account = await make_account(db_session, name="Encore Co", assigned_to_id=owner)
    await make_deal(db_session, account, stage="closed_won")  # a piece can only be about a customer
    assert (await api.put(SETTINGS, headers=admin, json={"email_link_approval": True, "chains": {"account_page": [{"label": "Account owner", "role": "account_owner"}, {"label": "Final", "approver_id": str(raghav)}]}})).status_code == 200
    return mine, raghav_h, owner, owner_h, account


async def test_a_sales_account_owner_approves_their_step_through_the_link_and_sees_nothing_else(api, db_session):
    mine, raghav_h, owner, owner_h, account = await _setup(api, db_session)
    pid, token = await _piece_waiting_on_the_owner(api, db_session, mine, account, "Encore page")
    other, other_token = await _piece_waiting_on_the_owner(api, db_session, mine, account, "Another page")

    seen = await api.post(VIEW, headers=owner_h, json={"token": token})
    assert seen.status_code == 200, seen.text
    assert set(seen.json()) == {"piece_id", "title", "kind", "body", "requested_by", "step", "status"}  # only what the decision needs
    assert seen.json()["title"] == "Encore page" and seen.json()["step"] == "Step 1 of 2: Account owner"
    assert (await api.post(VIEW, headers=owner_h, json={"token": token})).status_code == 200  # reading does not use the link up

    # nothing else: no list, no other piece, no in-app approve, no settings
    assert (await api.get(PIECES, headers=owner_h)).status_code == 403
    assert (await api.get(f"{PIECES}/{pid}", headers=owner_h)).status_code == 403
    assert (await api.get(f"{PIECES}/{other}", headers=owner_h)).status_code == 403
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=owner_h)).status_code == 403
    assert (await api.get(SETTINGS, headers=owner_h)).status_code == 403

    done = await api.post(APPROVE, headers=owner_h, json={"token": token})
    assert done.status_code == 200, done.text
    assert done.json()["events"] == []  # the team's own discussion stays inside Marketing
    assert done.json()["approver"]["name"] and done.json()["status"] == "in_review"  # step one done: it moved on to the next approver
    assert (await api.get(f"{PIECES}/{other}", headers=mine)).json()["status"] == "in_review"  # a token for one piece never touched another
    assert (await api.post(APPROVE, headers=owner_h, json={"token": token})).status_code == 409  # used once
    assert (await api.post(VIEW, headers=owner_h, json={"token": token})).status_code == 409
    assert (await api.post(APPROVE, headers=owner_h, json={"token": other_token})).status_code == 200  # the second piece has its own token


async def test_the_link_is_for_its_named_approver_only_and_can_send_back(api, db_session):
    mine, raghav_h, owner, owner_h, account = await _setup(api, db_session)
    pid, token = await _piece_waiting_on_the_owner(api, db_session, mine, account, "Encore page")
    _, stranger_h = await _sales(db_session)
    assert (await api.post(VIEW, headers=stranger_h, json={"token": token})).status_code == 403  # another Sales rep with the same link
    assert (await api.post(APPROVE, headers=stranger_h, json={"token": token})).status_code == 403
    assert (await api.post(BACK, headers=stranger_h, json={"token": token, "body": "No."})).status_code == 403
    assert (await api.post(VIEW, headers=owner_h, json={"token": "not-a-real-token-at-all-nope"})).status_code == 422

    back = await api.post(BACK, headers=owner_h, json={"token": token, "body": "Our logo is out of date."})
    assert back.status_code == 200 and back.json()["status"] == "sent_back" and back.json()["events"] == []
    assert (await api.post(BACK, headers=owner_h, json={"token": token, "body": "Again."})).status_code in (409, 422)  # used once
    mine_view = (await api.get(f"{PIECES}/{pid}", headers=mine)).json()
    assert [e for e in mine_view["events"] if e["kind"] == "sent_back"][0]["body"] == "Our logo is out of date."


async def test_a_link_is_refused_while_links_are_off(api, db_session):
    mine, _, owner, owner_h, account = await _setup(api, db_session)
    pid, token = await _piece_waiting_on_the_owner(api, db_session, mine, account, "Encore page")
    _, admin = await _admin(db_session)
    await api.put(SETTINGS, headers=admin, json={"email_link_approval": False})
    assert (await api.post(VIEW, headers=owner_h, json={"token": token})).status_code == 403
    assert (await api.post(APPROVE, headers=owner_h, json={"token": token})).status_code == 403
