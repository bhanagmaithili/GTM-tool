"""Client permissions (Marketing, P-18): recorded on customer accounts only, a granted one needs its sign-off, every change is logged, the case-study check follows them, Marketing only."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text

from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/client-permissions"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _customer(session, name="Encore Co"):
    account = await make_account(session, name=name)
    await make_deal(session, account, stage="closed_won")
    return account


async def test_only_a_customer_can_have_a_permission_and_a_granted_one_needs_who_and_the_sign_off(api, db_session):
    _, mine = await _marketer(db_session)
    customer, prospect = await _customer(db_session), await make_account(db_session, name="Not Yet Inc")

    assert (await api.post(URL, headers=mine, json={"account_id": str(prospect), "kind": "logo"})).status_code == 422  # no Closed Won deal
    listed = (await api.get(f"{URL}/customers?q=enc", headers=mine)).json()
    assert [a["name"] for a in listed] == ["Encore Co"]

    asked = await api.post(URL, headers=mine, json={"account_id": str(customer), "kind": "case_study", "scope": "Named case study, with numbers"})
    assert asked.status_code == 201 and asked.json()["status"] == "requested"
    bad = {"account_id": str(customer), "kind": "logo", "status": "granted"}
    assert (await api.post(URL, headers=mine, json=bad)).status_code == 422  # who agreed?
    assert (await api.post(URL, headers=mine, json={**bad, "granted_by_name": "Jo Park"})).status_code == 422  # and the sign-off?
    ok = await api.post(URL, headers=mine, json={**bad, "granted_by_name": "Jo Park", "evidence_url": "https://drive.example/signoff.pdf", "expires_on": "2099-01-01"})
    assert ok.status_code == 201, ok.text
    assert ok.json()["status"] == "granted" and ok.json()["granted_on"] is not None
    assert (await api.post(URL, headers=mine, json={**bad, "granted_by_name": "Jo", "evidence_url": "x", "granted_on": "2026-05-01", "expires_on": "2026-04-01"})).status_code == 422


async def test_changes_are_logged_with_what_they_were_and_a_lapsed_permission_reads_expired(api, db_session):
    user, mine = await _marketer(db_session)
    customer = await _customer(db_session)
    made = (await api.post(URL, headers=mine, json={"account_id": str(customer), "kind": "quote"})).json()
    pid = made["id"]
    assert (await api.patch(f"{URL}/{pid}", headers=mine, json={"status": "granted"})).status_code == 422
    changed = await api.patch(f"{URL}/{pid}", headers=mine, json={"status": "granted", "granted_by_name": "Jo Park", "evidence_url": "https://mail.example/t/1"})
    assert changed.status_code == 200 and changed.json()["status"] == "granted"
    log = changed.json()["events"]
    assert [e["kind"] for e in log] == ["created", "changed"] and "status: requested -> granted" in log[1]["body"] and log[1]["by"]["id"] == str(user)
    yesterday = (utc_now_naive().date() - timedelta(days=1)).isoformat()
    lapsed = (await api.patch(f"{URL}/{pid}", headers=mine, json={"granted_on": "2025-01-01", "expires_on": yesterday})).json()
    assert (lapsed["status"], lapsed["recorded_status"]) == ("expired", "granted")
    assert [p["status"] for p in (await api.get(f"{URL}?account_id={customer}", headers=mine)).json()] == ["expired"]
    nochange = await api.patch(f"{URL}/{pid}", headers=mine, json={"status": "granted"})
    assert len(nochange.json()["events"]) == len(lapsed["events"])  # nothing changed, nothing logged
    assert (await api.delete(f"{URL}/{pid}", headers=mine)).status_code == 405  # nothing is deleted: withdraw it instead


async def test_the_case_study_check_is_blocked_until_a_valid_sign_off_and_an_admin_can_turn_the_rule_off(api, db_session):
    _, mine = await _marketer(db_session)
    admin = await make_user(db_session, role="admin")
    customer = await _customer(db_session)
    check = lambda: api.get(f"{URL}/signoff?account_id={customer}", headers=mine)  # noqa: E731

    first = (await check()).json()
    assert first["ok"] is False and "No sign-off" in first["reason"]
    made = (await api.post(URL, headers=mine, json={"account_id": str(customer), "kind": "case_study"})).json()
    assert "asked for" in (await check()).json()["reason"]
    await api.patch(f"{URL}/{made['id']}", headers=mine, json={"status": "granted", "granted_by_name": "Jo", "evidence_url": "https://x.example/f"})
    assert (await check()).json() == {"ok": True, "reason": None, "permission_id": made["id"]}
    await api.patch(f"{URL}/{made['id']}", headers=mine, json={"status": "withdrawn"})
    assert (await check()).json()["ok"] is False

    assert (await api.put("/api/v2/advocacy/settings", headers=mine, json={"case_study_needs_signoff": False})).status_code == 403  # a marketer may not change the rule
    assert (await api.get("/api/v2/advocacy/settings", headers=mine)).json() == {"case_study_needs_signoff": True, "ask_cooldown_days": 90}
    off = await api.put("/api/v2/advocacy/settings", headers={**bearer(token_for(admin, "admin")), **MARKETING}, json={"case_study_needs_signoff": False})
    assert off.json() == {"case_study_needs_signoff": False, "ask_cooldown_days": 90}
    assert (await check()).json()["ok"] is True


async def test_nobody_outside_marketing_can_read_or_touch_a_permission_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    customer = await _customer(db_session)
    pid = (await api.post(URL, headers=mine, json={"account_id": str(customer), "kind": "logo"})).json()["id"]
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [
                await api.get(URL, headers=headers), await api.get(f"{URL}/customers", headers=headers), await api.get(f"{URL}/signoff?account_id={customer}", headers=headers),
                await api.get("/api/v2/advocacy/settings", headers=headers), await api.put("/api/v2/advocacy/settings", headers=headers, json={"case_study_needs_signoff": False}),
                await api.post(URL, headers=headers, json={"account_id": str(customer), "kind": "logo"}), await api.get(f"{URL}/{pid}", headers=headers),
                await api.patch(f"{URL}/{pid}", headers=headers, json={"status": "withdrawn"}),
            ]  # fmt: skip
            assert [c.status_code for c in calls] == [403] * 8, (role, headers.get(workspace.HEADER), [c.status_code for c in calls])
    assert (await api.get(f"{URL}/{pid}", headers=mine)).json()["recorded_status"] == "requested"  # untouched
