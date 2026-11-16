"""Cross-review fixes (Sourcing, findings 2, 3, 21): a fact's approver cannot be reassigned mid-chain, a content change mid-chain restarts the steps, and the last step's person is not left as the approver."""
from __future__ import annotations

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL, SETTINGS = "/api/v2/client-facts", "/api/v2/content-pieces/settings"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), **MARKETING}


def _fact(account, **over):
    return {"account_id": str(account), "claim": "Cut onboarding from 14 to 6 weeks", "value": "6 weeks", "source_url": "https://mail.example/t/42", **over}


async def _two_steps(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    first, first_h = await _marketer(db_session)
    last, last_h = await _marketer(db_session, "marketing_head")
    other, other_h = await _marketer(db_session)
    account = await make_account(db_session, name="Encore Co")
    steps = [{"label": "Keeper check", "approver_id": str(first)}, {"label": "Final approval", "approver_id": str(last)}]
    assert (await api.put(SETTINGS, headers=admin, json={"chains": {"fact_new": steps}})).status_code == 200
    fid = (await api.post(URL, headers=mine, json=_fact(account))).json()["id"]
    return fid, mine, first, first_h, last, last_h, other, other_h, admin


async def test_a_step_approver_cannot_be_reassigned_to_someone_else_mid_chain(api, db_session):
    fid, mine, first, first_h, last, last_h, other, other_h, admin = await _two_steps(api, db_session)
    assert (await api.post(f"{URL}/{fid}/approve", headers=first_h)).json()["approver"]["id"] == str(last)  # step one done: the final approver is up
    assert (await api.patch(f"{URL}/{fid}", headers=other_h, json={"approver_id": str(other)})).status_code == 409  # not by someone who wants to approve it themselves
    assert (await api.get(f"{URL}/{fid}", headers=mine)).json()["approver"]["id"] == str(last)
    assert (await api.post(f"{URL}/{fid}/approve", headers=other_h)).status_code == 403


async def test_changing_what_a_fact_says_mid_chain_restarts_the_steps(api, db_session):
    fid, mine, first, first_h, last, last_h, other, other_h, admin = await _two_steps(api, db_session)
    await api.post(f"{URL}/{fid}/approve", headers=first_h)  # the keeper approved "6 weeks"
    changed = await api.patch(f"{URL}/{fid}", headers=mine, json={"value": "2 weeks"})
    assert changed.status_code == 200 and changed.json()["recorded_status"] == "draft"
    assert "chain_restarted" in [e["kind"] for e in changed.json()["events"]]
    assert (await api.post(f"{URL}/{fid}/approve", headers=last_h)).status_code == 403  # the final approver cannot approve text the keeper never saw
    again = (await api.post(f"{URL}/{fid}/approve", headers=first_h)).json()
    assert again["recorded_status"] == "draft" and again["approver"]["id"] == str(last) and again["approval_step"] == "Step 2 of 2: Final approval"


async def test_a_notes_only_change_mid_chain_keeps_the_steps(api, db_session):
    fid, mine, first, first_h, last, last_h, other, other_h, admin = await _two_steps(api, db_session)
    await api.post(f"{URL}/{fid}/approve", headers=first_h)
    kept = await api.patch(f"{URL}/{fid}", headers=mine, json={"notes": "Checked with the customer"})
    assert kept.status_code == 200 and kept.json()["approver"]["id"] == str(last) and "chain_restarted" not in [e["kind"] for e in kept.json()["events"]]


async def test_after_the_last_step_the_approver_is_cleared_so_a_reopen_does_not_leave_a_stale_one(api, db_session):
    fid, mine, first, first_h, last, last_h, other, other_h, admin = await _two_steps(api, db_session)
    await api.post(f"{URL}/{fid}/approve", headers=first_h)
    done = (await api.post(f"{URL}/{fid}/approve", headers=last_h)).json()
    assert done["recorded_status"] == "approved" and done["approver"] is None
