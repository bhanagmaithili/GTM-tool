"""Content pieces linked to a customer and approved facts: approval waits for the customer's sign-off (P-18) and for every fact to be approved and unexpired (P-27)."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
PIECES, FACTS, PERMS = "/api/v2/content-pieces", "/api/v2/client-facts", "/api/v2/client-permissions"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _customer(session, name="Encore Co"):
    account = await make_account(session, name=name)
    await make_deal(session, account, stage="closed_won")
    return account


async def _fact(api, mine, theirs, account, claim="Cut onboarding from 14 to 6 weeks", approve=True, expires_on=None):
    body = {"account_id": str(account), "claim": claim, "value": "6 weeks", "source_url": "https://mail.example/t/42", **({"expires_on": expires_on} if expires_on else {})}
    fid = (await api.post(FACTS, headers=mine, json=body)).json()["id"]
    if approve:
        assert (await api.post(f"{FACTS}/{fid}/approve", headers=theirs)).status_code == 200
    return fid


async def _in_review(api, mine, approver, **extra):
    made = await api.post(PIECES, headers=mine, json={"title": "Encore story", "kind": "case_study", "body": "How Encore did it.", "approver_id": str(approver), **extra})
    assert made.status_code == 201, made.text
    pid = made.json()["id"]
    assert (await api.post(f"{PIECES}/{pid}/submit", headers=mine)).status_code == 200
    return pid


async def test_a_case_study_cannot_be_approved_without_a_customer_and_that_customers_sign_off(api, db_session):
    _, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    customer = await _customer(db_session)

    pid = await _in_review(api, mine, approver)
    blocked = await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    assert blocked.status_code == 409 and "which customer" in blocked.json()["detail"]

    await api.post(f"{PIECES}/{pid}/send-back", headers=theirs, json={"body": "Pick the customer."})
    linked = await api.patch(f"{PIECES}/{pid}", headers=mine, json={"account_id": str(customer)})
    assert linked.json()["account"]["name"] == "Encore Co"
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    no_signoff = await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    assert no_signoff.status_code == 409 and "No sign-off is recorded" in str(no_signoff.json())

    perm = (await api.post(PERMS, headers=mine, json={"account_id": str(customer), "kind": "case_study"})).json()
    asked = await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    assert asked.status_code == 409 and "isn't in yet" in str(asked.json())
    await api.patch(f"{PERMS}/{perm['id']}", headers=mine, json={"status": "granted", "granted_by_name": "Jo Park", "evidence_url": "https://drive.example/signoff.pdf"})
    done = await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    assert done.status_code == 200 and done.json()["status"] == "approved"


async def test_a_fact_that_is_not_approved_or_has_expired_blocks_approval_and_facts_must_be_about_the_same_customer(api, db_session):
    _, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    other, third = await _marketer(db_session)
    customer, elsewhere = await _customer(db_session), await _customer(db_session, "Other Co")
    good = await _fact(api, mine, theirs, customer)
    draft = await _fact(api, mine, theirs, customer, claim="Saved $2M", approve=False)
    foreign = await _fact(api, mine, theirs, elsewhere, claim="Other number")

    assert (await api.post(PIECES, headers=mine, json={"title": "Post", "fact_ids": [good]})).status_code == 422  # facts need a customer
    mixed = await api.post(PIECES, headers=mine, json={"title": "Post", "account_id": str(customer), "fact_ids": [foreign]})
    assert mixed.status_code == 422 and "different customer" in mixed.json()["detail"]

    pid = await _in_review(api, mine, approver, kind="post", account_id=str(customer), fact_ids=[good, draft])
    assert [f["status"] for f in (await api.get(f"{PIECES}/{pid}", headers=mine)).json()["facts"]] == ["approved", "draft"]
    # a post that names a customer needs the customer's logo-and-name permission, then the draft fact still blocks
    perm = (await api.post(PERMS, headers=mine, json={"account_id": str(customer), "kind": "logo"})).json()
    await api.patch(f"{PERMS}/{perm['id']}", headers=mine, json={"status": "granted", "granted_by_name": "Jo", "evidence_url": "https://x.example/f"})
    blocked = await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    assert blocked.status_code == 409 and "Saved $2M" in str(blocked.json()) and "isn't approved yet" in str(blocked.json())

    assert (await api.post(f"{FACTS}/{draft}/approve", headers=third)).status_code == 200
    await db_session.execute(text("UPDATE client_facts SET expires_on = '2020-01-01' WHERE id = :id"), {"id": draft})
    await db_session.commit()
    expired = await api.post(f"{PIECES}/{pid}/approve", headers=theirs)
    assert expired.status_code == 409 and "has expired" in str(expired.json())

    await api.post(f"{PIECES}/{pid}/send-back", headers=theirs, json={"body": "Drop the old figure."})
    assert (await api.patch(f"{PIECES}/{pid}", headers=mine, json={"fact_ids": [good]})).json()["facts"][0]["claim"].startswith("Cut onboarding")
    await api.post(f"{PIECES}/{pid}/submit", headers=mine)
    assert (await api.post(f"{PIECES}/{pid}/approve", headers=theirs)).status_code == 200
    assert other  # a second marketer exists only to approve the fact


async def test_changing_the_customer_clears_the_facts_and_a_piece_with_no_customer_is_unchanged(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    customer, elsewhere = await _customer(db_session), await _customer(db_session, "Other Co")
    fid = await _fact(api, mine, theirs, customer)
    piece = (await api.post(PIECES, headers=mine, json={"title": "Post", "account_id": str(customer), "fact_ids": [fid]})).json()
    moved = (await api.patch(f"{PIECES}/{piece['id']}", headers=mine, json={"account_id": str(elsewhere)})).json()
    assert (moved["account"]["name"], moved["facts"]) == ("Other Co", [])
    plain = (await api.post(PIECES, headers=mine, json={"title": "Plain post"})).json()
    assert (plain["account"], plain["facts"]) == (None, [])


async def test_nobody_outside_marketing_can_link_a_customer_or_facts_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    customer = await _customer(db_session)
    pid = (await api.post(PIECES, headers=mine, json={"title": "Post", "account_id": str(customer)})).json()["id"]
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [await api.post(PIECES, headers=headers, json={"title": "x", "account_id": str(customer)}), await api.get(f"{PIECES}/{pid}", headers=headers),
                     await api.patch(f"{PIECES}/{pid}", headers=headers, json={"account_id": None}), await api.post(f"{PIECES}/{pid}/approve", headers=headers)]  # fmt: skip
            assert [c.status_code for c in calls] == [403] * 4, (role, headers.get(workspace.HEADER), [c.status_code for c in calls])
