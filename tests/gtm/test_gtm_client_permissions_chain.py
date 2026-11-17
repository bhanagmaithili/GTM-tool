"""X-6 (f): a client-permission change that WIDENS use waits for approval steps (account owner, keeper, final approver); narrowing applies at once; until approved nothing in force changes; no steps = as before."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL, SETTINGS = "/api/v2/client-permissions", "/api/v2/content-pieces/settings"
SIGNOFF = "https://drive.example/signoff.pdf"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _admin(session):
    user = await make_user(session, role="admin")
    return user, {**bearer(token_for(user, "admin")), **MARKETING}


async def _customer(session, owner=None, name="Encore Co"):
    account = await make_account(session, name=name, assigned_to_id=owner)
    await make_deal(session, account, stage="closed_won")
    return account


def _grant(account, **over):
    return {"account_id": str(account), "kind": "case_study", "status": "granted", "granted_by_name": "Jo Park", "evidence_url": SIGNOFF, "scope": "Named case study", **over}


async def _steps(api, admin, steps):
    assert (await api.put(SETTINGS, headers=admin, json={"chains": {"permission_change": steps}})).status_code == 200


async def _in_force(api, headers, account) -> bool:
    return (await api.get(f"{URL}/signoff?account_id={account}&kind=case_study", headers=headers)).json()["ok"]


async def test_with_no_steps_a_grant_applies_at_once_as_before(api, db_session):
    _, mine = await _marketer(db_session)
    account = await _customer(db_session)
    made = (await api.post(URL, headers=mine, json=_grant(account))).json()
    assert made["status"] == "granted" and made["pending"] is None and await _in_force(api, mine, account)


async def test_a_new_grant_waits_for_owner_keeper_and_final_approver_and_is_not_in_force_until_the_last(api, db_session):
    _, admin = await _admin(db_session)
    proposer, mine = await _marketer(db_session)
    owner, owner_h = await _marketer(db_session)
    keeper, keeper_h = await _marketer(db_session)
    final, final_h = await _marketer(db_session, "marketing_head")
    account = await _customer(db_session, owner=owner)
    await _steps(api, admin, [{"label": "Owner check", "role": "account_owner"}, {"label": "Keeper check", "approver_id": str(keeper)}, {"label": "Final approval", "approver_id": str(final)}])

    made = (await api.post(URL, headers=mine, json=_grant(account))).json()
    pid = made["id"]
    assert made["status"] == "requested" and made["pending"]["step"] == "Step 1 of 3: Owner check" and made["pending"]["approver"]["id"] == str(owner)
    assert "status: requested -> granted" in made["pending"]["summary"] and not await _in_force(api, mine, account)

    assert (await api.post(f"{URL}/{pid}/pending/approve", headers=mine)).status_code == 403  # the proposer
    assert (await api.post(f"{URL}/{pid}/pending/approve", headers=keeper_h)).status_code == 403  # not their step yet
    one = (await api.post(f"{URL}/{pid}/pending/approve", headers=owner_h)).json()
    assert one["status"] == "requested" and one["pending"]["step"] == "Step 2 of 3: Keeper check"
    assert (await api.post(f"{URL}/{pid}/pending/approve", headers=owner_h)).status_code == 403
    two = (await api.post(f"{URL}/{pid}/pending/approve", headers=keeper_h)).json()
    assert two["pending"]["step"] == "Step 3 of 3: Final approval" and not await _in_force(api, mine, account)
    done = (await api.post(f"{URL}/{pid}/pending/approve", headers=final_h)).json()
    assert done["status"] == "granted" and done["pending"] is None and done["granted_on"] is not None and await _in_force(api, mine, account)
    kinds = [e["kind"] for e in done["events"]]
    assert kinds == ["created", "change_requested", "step_approved", "step_approved", "changed"], kinds
    assert (await api.post(f"{URL}/{pid}/pending/approve", headers=final_h)).status_code == 409  # nothing waiting


FIRST, WIDER, NARROWER, WIDEST = ((date.today() + timedelta(days=n)).isoformat() for n in (180, 545, 60, 900))  # relative to today, never a fixed calendar date


async def test_widening_a_granted_permission_waits_but_narrowing_notes_and_withdrawing_apply_at_once(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    keeper, keeper_h = await _marketer(db_session)
    account = await _customer(db_session)
    made = (await api.post(URL, headers=mine, json=_grant(account, expires_on=FIRST))).json()  # no steps yet: granted at once
    pid = made["id"]
    await _steps(api, admin, [{"label": "Keeper check", "approver_id": str(keeper)}])

    later = (await api.patch(f"{URL}/{pid}", headers=mine, json={"expires_on": WIDER, "notes": "ask again in spring"})).json()
    assert later["expires_on"] == FIRST and later["notes"] == "ask again in spring"  # the date waits, the notes do not
    assert later["pending"]["step"] == "Step 1 of 1: Keeper check" and WIDER in later["pending"]["summary"] and later["status"] == "granted"
    assert (await api.patch(f"{URL}/{pid}", headers=mine, json={"scope": "Wider scope"})).status_code == 409  # one change at a time

    earlier = (await api.patch(f"{URL}/{pid}", headers=mine, json={"expires_on": NARROWER})).json()  # narrowing: at once
    assert earlier["expires_on"] == NARROWER and earlier["pending"] is None  # the waiting change only proposed the later date, which the narrowing removes (review fix 14)
    withdrawn = (await api.patch(f"{URL}/{pid}", headers=mine, json={"status": "withdrawn"})).json()
    assert withdrawn["status"] == "withdrawn" and withdrawn["pending"] is None and not await _in_force(api, mine, account)
    assert "change_cancelled" in [e["kind"] for e in withdrawn["events"]]

    regrant = (await api.patch(f"{URL}/{pid}", headers=mine, json={"status": "granted", "expires_on": WIDEST})).json()  # widening again: waits
    assert regrant["status"] == "withdrawn" and regrant["pending"] is not None and not await _in_force(api, mine, account)
    approved = (await api.post(f"{URL}/{pid}/pending/approve", headers=keeper_h)).json()
    assert approved["status"] == "granted" and approved["expires_on"] == WIDEST and approved["pending"] is None and await _in_force(api, mine, account)


async def test_a_waiting_change_can_be_cancelled_by_its_proposer_and_leaves_the_permission_as_it_was(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    _, other = await _marketer(db_session)
    keeper, _ = await _marketer(db_session)
    account = await _customer(db_session)
    pid = (await api.post(URL, headers=mine, json=_grant(account, kind="logo"))).json()["id"]
    await _steps(api, admin, [{"label": "Keeper check", "approver_id": str(keeper)}])
    waiting = (await api.patch(f"{URL}/{pid}", headers=mine, json={"scope": "Logo on the website and in decks"})).json()
    assert waiting["pending"] is not None and waiting["scope"] == "Named case study"
    assert (await api.post(f"{URL}/{pid}/pending/cancel", headers=other, json={})).status_code == 403
    gone = (await api.post(f"{URL}/{pid}/pending/cancel", headers=mine, json={"reason": "wrong customer"})).json()
    assert gone["pending"] is None and gone["scope"] == "Named case study" and gone["status"] == "granted"
    assert gone["events"][-1]["kind"] == "change_cancelled" and gone["events"][-1]["body"] == "wrong customer"
    assert (await api.post(f"{URL}/{pid}/pending/cancel", headers=mine, json={})).status_code == 409


async def test_a_step_with_nobody_behind_it_stops_the_change_with_a_plain_message(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    account = await _customer(db_session)  # no owner
    await _steps(api, admin, [{"label": "Owner check", "role": "account_owner"}])
    stopped = await api.post(URL, headers=mine, json=_grant(account))
    assert stopped.status_code == 422 and "account owner" in stopped.text
    skipped = await api.put(SETTINGS, headers=admin, json={"chains": {"permission_change": [{"label": "Owner check", "role": "account_owner", "optional": True}]}})
    assert skipped.status_code == 200
    assert (await api.post(URL, headers=mine, json=_grant(account))).json()["status"] == "granted"  # every step optional and empty: as before


async def test_nobody_outside_marketing_can_approve_or_cancel_a_waiting_change(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    keeper, _ = await _marketer(db_session)
    account = await _customer(db_session)
    await _steps(api, admin, [{"label": "Keeper check", "approver_id": str(keeper)}])
    pid = (await api.post(URL, headers=mine, json=_grant(account))).json()["id"]
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [await api.post(f"{URL}/{pid}/pending/approve", headers=headers), await api.post(f"{URL}/{pid}/pending/cancel", headers=headers, json={})]
            assert [c.status_code for c in calls] == [403, 403], (role, headers.get(workspace.HEADER))
    assert (await api.get(f"{URL}/{pid}", headers=mine)).json()["pending"] is not None  # untouched
