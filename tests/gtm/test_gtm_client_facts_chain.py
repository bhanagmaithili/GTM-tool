"""X-6 (e): approval steps for approved facts: a NEW fact goes owner -> keeper -> final approver, a change needs the owner and the keeper, and a kind with no steps keeps one approver."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL, SETTINGS = "/api/v2/client-facts", "/api/v2/content-pieces/settings"
SOURCE = "https://mail.example/t/42"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), **MARKETING}


def _fact(account, **over):
    return {"account_id": str(account), "claim": "Cut onboarding from 14 to 6 weeks", "value": "6 weeks", "source_url": SOURCE, **over}


async def _steps(api, admin, **kinds):
    assert (await api.put(SETTINGS, headers=admin, json={"chains": kinds})).status_code == 200


async def test_a_new_fact_goes_through_owner_keeper_and_final_approver_in_order(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    owner, owner_h = await _marketer(db_session)
    keeper, keeper_h = await _marketer(db_session)
    final, final_h = await _marketer(db_session, "marketing_head")
    account = await make_account(db_session, name="Encore Co", assigned_to_id=owner)
    await _steps(api, admin, fact_new=[{"label": "Owner check", "role": "account_owner"}, {"label": "Keeper check", "approver_id": str(keeper)}, {"label": "Final approval", "approver_id": str(final)}])
    fid = (await api.post(URL, headers=mine, json=_fact(account))).json()["id"]
    assert (await api.post(f"{URL}/{fid}/approve", headers=keeper_h)).status_code == 403  # not their turn: the owner is first
    first = (await api.post(f"{URL}/{fid}/approve", headers=owner_h)).json()
    assert first["recorded_status"] == "draft" and first["approver"]["id"] == str(keeper) and first["approval_step"] == "Step 2 of 3: Keeper check"
    assert (await api.post(f"{URL}/{fid}/approve", headers=owner_h)).status_code == 403  # the owner cannot also do the next step
    second = (await api.post(f"{URL}/{fid}/approve", headers=keeper_h)).json()
    assert second["recorded_status"] == "draft" and second["approver"]["id"] == str(final)
    done = (await api.post(f"{URL}/{fid}/approve", headers=final_h)).json()
    assert done["recorded_status"] == "approved" and done["usable"] is True and done["approval_step"] is None
    assert [e["kind"] for e in done["events"]].count("step_approved") == 2


async def test_a_change_to_an_approved_fact_needs_only_the_owner_and_the_keeper(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    owner, owner_h = await _marketer(db_session)
    keeper, keeper_h = await _marketer(db_session)
    final, final_h = await _marketer(db_session, "marketing_head")
    account = await make_account(db_session, name="Encore Co", assigned_to_id=owner)
    await _steps(api, admin,
                 fact_new=[{"label": "Keeper check", "approver_id": str(keeper)}, {"label": "Final approval", "approver_id": str(final)}],
                 fact_edit=[{"label": "Owner check", "role": "account_owner"}, {"label": "Keeper check", "approver_id": str(keeper)}])  # fmt: skip
    fid = (await api.post(URL, headers=mine, json=_fact(account))).json()["id"]
    await api.post(f"{URL}/{fid}/approve", headers=keeper_h)
    assert (await api.post(f"{URL}/{fid}/approve", headers=final_h)).json()["recorded_status"] == "approved"
    reopened = (await api.patch(f"{URL}/{fid}", headers=mine, json={"value": "5 weeks"})).json()
    assert reopened["recorded_status"] == "draft"
    first = (await api.post(f"{URL}/{fid}/approve", headers=owner_h)).json()
    assert first["approval_step"] == "Step 2 of 2: Keeper check"
    assert (await api.post(f"{URL}/{fid}/approve", headers=keeper_h)).json()["recorded_status"] == "approved"


async def test_an_optional_owner_step_is_skipped_for_a_customer_typed_by_name_and_a_required_one_stops(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    keeper, keeper_h = await _marketer(db_session)
    typed = {"customer_name": "Darwinbox", "claim": "Cut onboarding to 6 weeks", "value": "6 weeks", "source_url": SOURCE}
    await _steps(api, admin, fact_new=[{"label": "Owner check", "role": "account_owner", "optional": True}, {"label": "Keeper check", "approver_id": str(keeper)}])
    fid = (await api.post(URL, headers=mine, json=typed)).json()["id"]
    assert (await api.post(f"{URL}/{fid}/approve", headers=keeper_h)).json()["recorded_status"] == "approved"  # one step left after the skip
    await _steps(api, admin, fact_new=[{"label": "Owner check", "role": "account_owner"}])
    other = (await api.post(URL, headers=mine, json={**typed, "customer_name": "Keka"})).json()["id"]
    stopped = await api.post(f"{URL}/{other}/approve", headers=keeper_h)
    assert stopped.status_code == 422 and "account owner" in stopped.text


async def test_a_kind_with_no_steps_keeps_one_approver_as_before(api, db_session):
    _, mine = await _marketer(db_session)
    other, other_h = await _marketer(db_session)
    account = await make_account(db_session, name="Encore Co")
    fid = (await api.post(URL, headers=mine, json=_fact(account))).json()["id"]
    done = (await api.post(f"{URL}/{fid}/approve", headers=other_h)).json()
    assert done["recorded_status"] == "approved" and done["approval_step"] is None


async def test_the_authors_rule_still_applies_at_every_step(api, db_session):
    _, admin = await _admin(db_session)
    author, mine = await _marketer(db_session)
    await _steps(api, admin, fact_new=[{"label": "Author check", "approver_id": str(author)}, {"label": "Keeper", "approver_id": str(author)}])
    account = await make_account(db_session, name="Encore Co")
    fid = (await api.post(URL, headers=mine, json=_fact(account))).json()["id"]
    assert (await api.post(f"{URL}/{fid}/approve", headers=mine)).status_code == 409  # someone else has to approve this


async def test_suggested_chains_fill_the_fact_kinds_when_the_keeper_and_final_approver_are_picked(api, db_session):
    _, admin = await _admin(db_session)
    keeper, _ = await _marketer(db_session)
    final, _ = await _marketer(db_session, "marketing_head")
    done = await api.post(f"{SETTINGS}/suggested-chains/apply", headers=admin, json={"keeper": str(keeper), "final": str(final)})
    kinds = {k["kind"]: k for k in done.json()["kinds"]}
    assert kinds["fact_new"]["state"] == "create" and kinds["fact_edit"]["state"] == "create" and kinds["page"]["state"] == "blocked"
    saved = (await api.get(SETTINGS, headers=admin)).json()["chains"]
    assert [(s["label"], s["optional"]) for s in saved["fact_new"]] == [("Owner check", True), ("Keeper check", False), ("Final approval", False)]
    assert [s["label"] for s in saved["fact_edit"]] == ["Owner check", "Keeper check"]
