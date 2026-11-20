"""Content pieces, R2: Mark as posted writes the URL to the asset, standing approvers per kind, and the approval link (OFF until an admin turns it on)."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _approved(api, db_session, **extra):
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session)
    pid = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Encore launch post", "kind": "post", "body": "Hi", "approver_id": str(approver), "channel": "LinkedIn company page", **extra})).json()["id"]
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    return pid, author, mine, approver, theirs


async def test_mark_as_posted_needs_a_url_and_writes_it_to_an_asset(api, db_session):
    pid, author, mine, approver, theirs = await _approved(api, db_session)
    url = f"/api/v2/content-pieces/{pid}/mark-posted"
    assert (await api.post(url, headers=mine, json={"url": "https://www.linkedin.com/posts/x"})).status_code == 409  # not approved yet
    await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)
    assert (await api.post(url, headers=theirs, json={"url": "https://www.linkedin.com/posts/x"})).status_code == 403  # the approver does not post it
    assert (await api.post(url, headers=mine, json={"url": "not an address"})).status_code == 422
    assert (await api.post(url, headers=mine, json={})).status_code == 422

    done = (await api.post(url, headers=mine, json={"url": "https://www.linkedin.com/posts/x"})).json()
    assert (done["status"], done["posted_url"], done["posted_at"] is not None, done["can_post"], done["events"][-1]["kind"]) == ("posted", "https://www.linkedin.com/posts/x", True, False, "posted")
    asset = (await api.get(f"/api/v2/marketing/assets/{done['asset_id']}", headers=mine)).json()
    assert (asset["url"], asset["status"], asset["kind"], asset["title"], asset["posted_at"] is not None) == ("https://www.linkedin.com/posts/x", "posted", "post", "Encore launch post", True)
    assert (await api.post(url, headers=mine, json={"url": "https://www.linkedin.com/posts/y"})).status_code == 409  # only once


async def test_an_address_another_asset_already_has_is_refused_and_nothing_is_marked(api, db_session):
    first = await _approved(api, db_session)
    second = await _approved(api, db_session)
    for pid, _, mine, _, theirs in (first, second):
        await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)
    assert (await api.post(f"/api/v2/content-pieces/{first[0]}/mark-posted", headers=first[2], json={"url": "https://example.com/a"})).status_code == 200
    clash = await api.post(f"/api/v2/content-pieces/{second[0]}/mark-posted", headers=second[2], json={"url": "https://example.com/a"})
    assert clash.status_code == 409
    assert (await api.get(f"/api/v2/content-pieces/{second[0]}", headers=second[2])).json()["status"] == "approved"


async def test_an_admin_sets_the_standing_approver_per_kind_and_new_drafts_use_it(api, db_session):
    admin = await make_user(db_session, role="admin")
    admin_headers = {**bearer(token_for(admin, "admin")), **MARKETING}
    approver, _ = await _marketer(db_session)
    author, mine = await _marketer(db_session)
    assert (await api.put("/api/v2/content-pieces/settings", headers=mine, json={"approvers": {"post": str(approver)}})).status_code == 403
    saved = (await api.put("/api/v2/content-pieces/settings", headers=admin_headers, json={"approvers": {"newsletter": str(approver)}})).json()
    assert saved["approvers"]["newsletter"]["id"] == str(approver) and saved["email_link_approval"] is False  # the link stays off
    made = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "May issue", "kind": "newsletter"})).json()
    assert made["approver"]["id"] == str(approver) and made["can_submit"]
    assert (await api.get("/api/v2/content-pieces/settings", headers=mine)).json()["approvers"]["newsletter"]["name"]


async def test_the_approval_link_is_off_by_default_then_single_use_for_its_approver_only(api, db_session):
    admin = await make_user(db_session, role="admin")
    admin_headers = {**bearer(token_for(admin, "admin")), **MARKETING}
    pid, author, mine, approver, theirs = await _approved(api, db_session)
    other, others = await _marketer(db_session)
    assert (await api.post(f"/api/v2/content-pieces/{pid}/approval-link", headers=mine)).status_code == 403  # off by default
    assert (await api.put("/api/v2/content-pieces/settings", headers=mine, json={"email_link_approval": True})).status_code == 403  # only an admin turns it on
    await api.put("/api/v2/content-pieces/settings", headers=admin_headers, json={"email_link_approval": True})

    assert (await api.post(f"/api/v2/content-pieces/{pid}/approval-link", headers=others)).status_code == 403  # not its author or approver
    link = await api.post(f"/api/v2/content-pieces/{pid}/approval-link", headers=mine)
    assert link.status_code == 201, link.text
    token = link.json()["url"].split("approve=")[1]
    by = "/api/v2/content-pieces/approve-by-link"
    assert (await api.post(by, headers=others, json={"token": token})).status_code == 403  # not signed in as the approver
    assert (await api.post(by, headers=theirs, json={"token": "x" * 30})).status_code == 422  # not a valid token
    ok = await api.post(by, headers=theirs, json={"token": token})
    assert ok.status_code == 200 and ok.json()["status"] == "approved" and ok.json()["events"][-1]["kind"] == "approved_by_link"
    assert (await api.post(by, headers=theirs, json={"token": token})).status_code == 409  # single use


async def test_the_author_cannot_use_their_own_link_to_approve_and_a_link_does_nothing_when_turned_off(api, db_session):
    admin = await make_user(db_session, role="admin")
    admin_headers = {**bearer(token_for(admin, "admin")), **MARKETING}
    await api.put("/api/v2/content-pieces/settings", headers=admin_headers, json={"email_link_approval": True})
    author, mine = await _marketer(db_session)
    pid = (await api.post("/api/v2/content-pieces", headers=mine, json={"title": "Own", "kind": "post", "body": "Text", "approver_id": str(author)})).json()["id"]
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    token = (await api.post(f"/api/v2/content-pieces/{pid}/approval-link", headers=mine)).json()["url"].split("approve=")[1]
    assert (await api.post("/api/v2/content-pieces/approve-by-link", headers=mine, json={"token": token})).status_code == 409  # someone else has to approve
    await api.put("/api/v2/content-pieces/settings", headers=admin_headers, json={"email_link_approval": False})
    assert (await api.post("/api/v2/content-pieces/approve-by-link", headers=mine, json={"token": token})).status_code == 403


async def test_sales_and_partner_roles_get_403_on_every_new_endpoint(api, db_session):
    pid, *_ = await _approved(api, db_session)
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), **MARKETING}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [
                ("get", "/api/v2/content-pieces/settings", None), ("put", "/api/v2/content-pieces/settings", {"email_link_approval": True}),
                ("post", f"/api/v2/content-pieces/{pid}/mark-posted", {"url": "https://example.com/z"}), ("post", f"/api/v2/content-pieces/{pid}/approval-link", None),
                ("post", "/api/v2/content-pieces/approve-by-link", {"token": "x" * 30}),
            ]
            for verb, path, body in calls:
                response = await getattr(api, verb)(path, headers=headers, **({"json": body} if body is not None else {}))
                assert response.status_code == 403, (role, verb, path, response.status_code)
