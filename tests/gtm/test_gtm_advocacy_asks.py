"""Advocacy asks (Marketing, P-10): the cool-down between asks to one customer is enforced by the server, outcomes follow their rules, the weekly report counts them, Marketing only."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text

from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/advocacy/asks"
SETTINGS = "/api/v2/advocacy/settings"


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _customer(session, name="Encore Co"):
    account = await make_account(session, name=name)
    await make_deal(session, account, stage="closed_won")
    return account


def _day(delta):
    return (utc_now_naive().date() + timedelta(days=delta)).isoformat()


async def test_a_second_ask_inside_the_cool_down_is_blocked_whoever_made_the_first_and_whatever_its_kind(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    customer, other = await _customer(db_session), await _customer(db_session, "Other Co")
    assert (await api.get(f"{SETTINGS}", headers=mine)).json()["ask_cooldown_days"] == 90

    first = await api.post(URL, headers=mine, json={"account_id": str(customer), "kind": "review", "contact_name": "Jo Park", "asked_on": _day(-10)})
    assert first.status_code == 201, first.text
    assert first.json()["next_ask_allowed_on"] == _day(80) and first.json()["can_record"] is True

    check = (await api.get(f"{URL}/eligibility?account_id={customer}", headers=theirs)).json()
    assert check["ok"] is False and check["next_allowed_on"] == _day(80) and "90-day rule" in check["reason"]
    blocked = await api.post(URL, headers=theirs, json={"account_id": str(customer), "kind": "case_study"})
    assert blocked.status_code == 409 and "next ask is allowed from" in blocked.json()["detail"]
    assert (await api.post(URL, headers=mine, json={"account_id": str(other), "kind": "review"})).status_code == 201  # another customer is fine
    assert len((await api.get(f"{URL}?account_id={customer}", headers=mine)).json()) == 1  # the blocked one was never stored


async def test_an_ask_older_than_the_rule_allows_another_and_an_admin_can_change_the_number_of_days(api, db_session):
    _, mine = await _marketer(db_session)
    admin = await make_user(db_session, role="admin")
    admin_headers = {**bearer(token_for(admin, "admin")), **MARKETING}
    customer = await _customer(db_session)
    await api.post(URL, headers=mine, json={"account_id": str(customer), "kind": "review", "asked_on": _day(-91)})
    assert (await api.get(f"{URL}/eligibility?account_id={customer}", headers=mine)).json()["ok"] is True  # 90 days have passed

    assert (await api.post(URL, headers=mine, json={"account_id": str(customer), "kind": "reference"})).status_code == 201
    assert (await api.put(SETTINGS, headers=mine, json={"ask_cooldown_days": 7})).status_code == 403  # a marketer may not change the rule
    assert (await api.put(SETTINGS, headers=admin_headers, json={"ask_cooldown_days": 7})).json()["ask_cooldown_days"] == 7
    assert (await api.put(SETTINGS, headers=admin_headers, json={"ask_cooldown_days": -1})).status_code == 422
    assert (await api.post(URL, headers=mine, json={"account_id": str(customer), "kind": "quote"})).status_code == 409  # inside 7 days of today's
    await api.put(SETTINGS, headers=admin_headers, json={"ask_cooldown_days": 0})
    assert (await api.post(URL, headers=mine, json={"account_id": str(customer), "kind": "quote"})).status_code == 201  # 0 turns the rule off


async def test_only_a_customer_can_be_asked_and_never_in_the_future(api, db_session):
    _, mine = await _marketer(db_session)
    prospect = await make_account(db_session, name="Not Yet Inc")
    customer = await _customer(db_session)
    assert (await api.post(URL, headers=mine, json={"account_id": str(prospect), "kind": "review"})).status_code == 422
    assert (await api.post(URL, headers=mine, json={"account_id": str(customer), "kind": "review", "asked_on": _day(2)})).status_code == 422


async def test_outcomes_follow_their_rules_and_only_the_asker_or_an_admin_records_them(api, db_session):
    _, mine = await _marketer(db_session)
    _, theirs = await _marketer(db_session)
    customer = await _customer(db_session)
    ask = (await api.post(URL, headers=mine, json={"account_id": str(customer), "kind": "review"})).json()
    aid = ask["id"]
    assert (await api.post(f"{URL}/{aid}/outcome", headers=theirs, json={"status": "agreed"})).status_code == 403
    assert (await api.get(f"{URL}", headers=theirs)).json()[0]["can_record"] is False
    assert (await api.post(f"{URL}/{aid}/outcome", headers=mine, json={"status": "done"})).status_code == 409  # not agreed yet
    quiet = await api.post(f"{URL}/{aid}/outcome", headers=mine, json={"status": "no_response", "note": "Two weeks, nothing"})
    assert quiet.json()["status"] == "no_response" and quiet.json()["can_record"] is True  # a quiet one can still be answered
    agreed = (await api.post(f"{URL}/{aid}/outcome", headers=mine, json={"status": "agreed"})).json()
    assert (agreed["status"], agreed["outcome_on"] is not None) == ("agreed", True)
    assert (await api.post(f"{URL}/{aid}/outcome", headers=mine, json={"status": "done", "note": "Review live on G2"})).json()["can_record"] is False
    assert (await api.post(f"{URL}/{aid}/outcome", headers=mine, json={"status": "declined"})).status_code == 409  # final


async def test_the_weekly_report_counts_asks_by_the_week_they_were_made_and_how_they_ended(api, db_session):
    _, mine = await _marketer(db_session)
    await api.put(SETTINGS, headers={**bearer(token_for(await make_user(db_session, role="admin"), "admin")), **MARKETING}, json={"ask_cooldown_days": 0})
    ids = []
    for name, ago in (("A Co", 1), ("B Co", 2), ("C Co", 9)):
        customer = await _customer(db_session, name)
        made = await api.post(URL, headers=mine, json={"account_id": str(customer), "kind": "review", "asked_on": _day(-ago)})
        ids.append(made.json()["id"])
    await api.post(f"{URL}/{ids[0]}/outcome", headers=mine, json={"status": "agreed"})
    await api.post(f"{URL}/{ids[2]}/outcome", headers=mine, json={"status": "declined"})

    weeks = (await api.get(f"{URL}/report?weeks=3", headers=mine)).json()["weeks"]
    assert len(weeks) == 3 and weeks[0]["week_start"] > weeks[1]["week_start"]
    totals = {k: sum(w[k] for w in weeks) for k in ("asked", "agreed", "declined", "still_open", "no_response", "done")}
    assert totals == {"asked": 3, "agreed": 1, "declined": 1, "still_open": 1, "no_response": 0, "done": 0}
    assert (await api.get(f"{URL}/report?weeks=0", headers=mine)).status_code == 422


async def test_nobody_outside_marketing_can_read_or_touch_an_ask_in_any_workspace(api, db_session):
    _, mine = await _marketer(db_session)
    customer = await _customer(db_session)
    aid = (await api.post(URL, headers=mine, json={"account_id": str(customer), "kind": "review"})).json()["id"]
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            calls = [
                await api.get(URL, headers=headers), await api.get(f"{URL}/eligibility?account_id={customer}", headers=headers), await api.get(f"{URL}/report", headers=headers),
                await api.post(URL, headers=headers, json={"account_id": str(customer), "kind": "review"}), await api.post(f"{URL}/{aid}/outcome", headers=headers, json={"status": "agreed"}),
            ]  # fmt: skip
            assert [c.status_code for c in calls] == [403] * 5, (role, headers.get(workspace.HEADER), [c.status_code for c in calls])
    assert (await api.get(URL, headers=mine)).json()[0]["status"] == "asked"  # untouched
