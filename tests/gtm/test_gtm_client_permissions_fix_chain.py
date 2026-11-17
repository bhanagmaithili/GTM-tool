"""Cross-review fixes (Sourcing, findings 8, 14, 16): a notes-only edit never cancels a waiting grant, narrowing an end date also removes the later one a waiting change proposed, and a notes-only edit of an expired permission starts no empty chain."""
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


async def _customer(session, name="Encore Co"):
    account = await make_account(session, name=name)
    await make_deal(session, account, stage="closed_won")
    return account


def _grant(account, **over):
    return {"account_id": str(account), "kind": "case_study", "status": "granted", "granted_by_name": "Jo Park", "evidence_url": SIGNOFF, "scope": "Named case study", **over}


async def _steps(api, admin, approver):
    assert (await api.put(SETTINGS, headers=admin, json={"chains": {"permission_change": [{"label": "Keeper check", "approver_id": str(approver)}]}})).status_code == 200


async def test_a_notes_only_edit_keeps_a_waiting_new_grant(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    keeper, _ = await _marketer(db_session)
    account = await _customer(db_session)
    await _steps(api, admin, keeper)
    made = (await api.post(URL, headers=mine, json=_grant(account))).json()
    assert made["status"] == "requested" and made["pending"] is not None
    after = (await api.patch(f"{URL}/{made['id']}", headers=mine, json={"notes": "Waiting on Jo's reply"})).json()
    assert after["pending"] is not None and after["status"] == "requested" and after["notes"] == "Waiting on Jo's reply"
    assert "change_cancelled" not in [e["kind"] for e in after["events"]]
    gone = (await api.patch(f"{URL}/{made['id']}", headers=mine, json={"status": "withdrawn"})).json()  # a real status change still ends it
    assert gone["pending"] is None and "change_cancelled" in [e["kind"] for e in gone["events"]]


async def test_narrowing_the_end_date_removes_the_later_one_a_waiting_change_proposed(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    keeper, keeper_h = await _marketer(db_session)
    account = await _customer(db_session)
    soon, later = date.today() + timedelta(days=60), date.today() + timedelta(days=200)
    made = (await api.post(URL, headers=mine, json=_grant(account, expires_on=soon.isoformat()))).json()  # no steps yet: granted at once
    assert made["status"] == "granted"
    await _steps(api, admin, keeper)
    waiting = (await api.patch(f"{URL}/{made['id']}", headers=mine, json={"expires_on": later.isoformat()})).json()
    assert waiting["pending"] is not None and waiting["expires_on"] == soon.isoformat()  # the later date waits for approval
    narrowed = date.today() + timedelta(days=30)
    after = (await api.patch(f"{URL}/{made['id']}", headers=mine, json={"expires_on": narrowed.isoformat()})).json()
    assert after["expires_on"] == narrowed.isoformat() and after["pending"] is None  # the later date can no longer come back on approval


async def test_a_notes_only_edit_of_a_granted_permission_starts_no_empty_chain(api, db_session):
    _, admin = await _admin(db_session)
    _, mine = await _marketer(db_session)
    keeper, _ = await _marketer(db_session)
    account = await _customer(db_session)
    made = (await api.post(URL, headers=mine, json=_grant(account))).json()
    await _steps(api, admin, keeper)
    after = (await api.patch(f"{URL}/{made['id']}", headers=mine, json={"notes": "Renewal talk in March"})).json()
    assert after["pending"] is None and after["status"] == "granted"
    assert "change_requested" not in [e["kind"] for e in after["events"]]
