"""Content pieces, Ask 12 and Ask 14: approval chains per kind (a product check before the final approver, the account owner first) and the new kinds (briefing, video, account page)."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

FACTS, PERMS = "/api/v2/client-facts", "/api/v2/client-permissions"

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
    await _chain(api, admin, "account_page", [{"label": "Account owner", "role": "account_owner"}, {"label": "Final", "approver_id": str(raghav)}])

    pid = await _draft(api, mine, "account_page")
    needs = await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    assert needs.status_code == 422 and "customer account" in needs.json()["detail"]
    await api.patch(f"{PIECES}/{pid}", headers=mine, json={"account_id": str(ownerless)})
    assert (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).status_code == 422
    await api.patch(f"{PIECES}/{pid}", headers=mine, json={"account_id": str(account)})
    sent = (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).json()
    assert sent["approver"]["id"] == str(owner)
    perm = (await api.post(PERMS, headers=mine, json={"account_id": str(account), "kind": "logo"})).json()  # a piece that names a customer needs that customer's permission at every step
    await api.patch(f"{PERMS}/{perm['id']}", headers=mine, json={"status": "granted", "granted_by_name": "Jo", "evidence_url": "https://x.example/f"})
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
    for bad in ([{"label": "Both", "approver_id": str(who), "role": "product"}], [{"label": "Neither"}], [{"label": f"s{i}", "approver_id": str(who)} for i in range(6)]):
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


async def test_roles_resolve_on_the_server_an_unfilled_optional_step_is_skipped_and_a_founder_can_sign_off_their_own_post(api, db_session):
    _, admin = await _admin(db_session)
    product, product_h = await _marketer(db_session)
    founder, founder_h = await _marketer(db_session)
    raghav, raghav_h = await _marketer(db_session, "marketing_head")
    await _chain(api, admin, "page", [{"label": "Product check", "role": "product"}, {"label": "Raghav", "approver_id": str(raghav)}])
    pid = await _draft(api, founder_h)
    stopped = await api.post(f"{PIECES}/{pid}/submit", headers=founder_h)
    assert stopped.status_code == 422 and "product reviewer" in stopped.json()["detail"]
    assert (await api.put(SETTINGS, headers=founder_h, json={"role_holders": {"product": str(product)}})).status_code == 403
    held = await api.put(SETTINGS, headers=admin, json={"role_holders": {"product": str(product)}})
    assert held.status_code == 200 and held.json()["role_holders"]["product"]["id"] == str(product)
    assert (await api.post(f"{PIECES}/{pid}/submit", headers=founder_h)).json()["approver"]["id"] == str(product)
    await api.put(SETTINGS, headers=admin, json={"role_holders": {"product": None}})

    # Founder posts: an optional named-answerer step (skipped while nobody is named), then the founder's own sign-off, then Raghav.
    await _chain(api, admin, "post", [{"label": "Answerer", "role": "named_answerer", "optional": True}, {"label": "Author sign-off", "role": "author"}, {"label": "Raghav", "approver_id": str(raghav)}])
    post = await _draft(api, founder_h, "post")
    sent = (await api.post(f"{PIECES}/{post}/submit", headers=founder_h)).json()
    assert [c["label"] for c in sent["chain"]] == ["Author sign-off", "Raghav"] and sent["approver"]["id"] == str(founder) and sent["can_review"] is True
    second = (await api.post(f"{PIECES}/{post}/approve", headers=founder_h)).json()  # the author may sign off their own post at the author step only
    assert second["approver"]["id"] == str(raghav) and second["can_review"] is False
    assert (await api.post(f"{PIECES}/{post}/approve", headers=founder_h)).status_code == 403
    assert (await api.post(f"{PIECES}/{post}/approve", headers=raghav_h)).json()["status"] == "approved"


async def test_a_chained_piece_is_refused_without_the_customers_sign_off_or_a_usable_fact_at_every_step_and_through_the_link(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    first, first_h = await _marketer(db_session)
    last, last_h = await _marketer(db_session, "marketing_head")
    third, third_h = await _marketer(db_session)
    customer = await make_account(db_session, name="Encore Co")
    await make_deal(db_session, customer, stage="closed_won")
    await _chain(api, admin, "post", [{"label": "Check", "approver_id": str(first)}, {"label": "Final", "approver_id": str(last)}])
    assert (await api.put(SETTINGS, headers=admin, json={"email_link_approval": True})).status_code == 200
    fact = (await api.post(FACTS, headers=mine, json={"account_id": str(customer), "claim": "Cut onboarding from 14 to 6 weeks", "value": "6 weeks", "source_url": "https://mail.example/t/42"})).json()["id"]
    pid = await _draft(api, mine, "post", account_id=str(customer), fact_ids=[fact])
    assert (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).status_code == 200

    async def by_link(headers, who):  # the author makes the single-use link for whoever is the approver now
        token = (await api.post(f"{PIECES}/{pid}/approval-link", headers=mine)).json()["url"].split("approve=")[1]
        return await api.post(f"{PIECES}/approve-by-link", headers=headers, json={"token": token})

    for call in (api.post(f"{PIECES}/{pid}/approve", headers=first_h), by_link(first_h, first)):  # step one, no sign-off on record
        refused = await call
        assert refused.status_code == 409 and "No sign-off is recorded" in str(refused.json())
    perm = (await api.post(PERMS, headers=mine, json={"account_id": str(customer), "kind": "logo"})).json()
    await api.patch(f"{PERMS}/{perm['id']}", headers=mine, json={"status": "granted", "granted_by_name": "Jo", "evidence_url": "https://x.example/f"})
    for call in (api.post(f"{PIECES}/{pid}/approve", headers=first_h), by_link(first_h, first)):  # sign-off in, but the fact is still a draft
        refused = await call
        assert refused.status_code == 409 and "isn't approved yet" in str(refused.json())
    assert (await api.post(f"{FACTS}/{fact}/approve", headers=third_h)).status_code == 200
    step = await api.post(f"{PIECES}/{pid}/approve", headers=first_h)
    assert step.status_code == 200 and step.json()["status"] == "in_review" and step.json()["approver"]["id"] == str(last)

    assert (await api.post(f"{FACTS}/{fact}/retire", headers=mine, json={})).status_code == 200  # between the steps the fact stops being usable
    for call in (api.post(f"{PIECES}/{pid}/approve", headers=last_h), by_link(last_h, last)):  # the last step refuses too
        refused = await call
        assert refused.status_code == 409 and "retired" in str(refused.json()).lower()
    assert (await api.get(f"{PIECES}/{pid}", headers=mine)).json()["status"] == "in_review"
