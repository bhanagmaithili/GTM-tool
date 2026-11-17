"""Permission naming from Approved facts (D37-1) and the 'Record permission' / quarterly review tasks (D37-3). Dates are all relative to today, never fixed."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select, text

from gtm.modules.advocacy import naming, permission_tasks
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.tasks.repo import tasks
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for
from tests.gtm.test_gtm_client_permissions import MARKETING, URL, _marketer

GRANT = {"status": "granted", "granted_by_name": "Jo Park", "evidence_url": "https://drive.example/signoff.pdf"}


async def _fact(session, account_id, *, named=True, stand_in=None, status="approved") -> None:
    await session.execute(text("INSERT INTO client_facts (id, account_id, named, anonymised_name, kind, claim, status) VALUES (:id, :a, :n, :s, 'number', 'cut onboarding from 14 to 6 weeks', :st)"),
                          {"id": uuid.uuid4(), "a": account_id, "n": named, "s": stand_in, "st": status})


async def _customer(session, name="Encore Co", days_ago=1, owner=None):
    account = await make_account(session, name=name, **({"assigned_to_id": owner} if owner else {}))
    await make_deal(session, account, stage="closed_won", stage_entered_at=utc_now_naive() - timedelta(days=days_ago))
    return account


async def _switch(session, *, on=True, keeper=None) -> None:
    settings = await load_settings(session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), permission_tasks.KEY: {"on": on, **({"keeper_id": str(keeper)} if keeper else {})}}
    await session.commit()


async def _mine(session, source):
    return (await session.execute(select(tasks).where(tasks.c.source == source))).all()


def test_naming_reads_the_facts_as_they_stand():
    assert naming.read_one([]) == ("unknown", None)
    assert naming.read_one([(True, None), (True, "x")]) == ("named", None)
    assert naming.read_one([(False, "a UK payroll provider"), (False, None)]) == ("anonymised", "a UK payroll provider")
    assert naming.read_one([(False, None)]) == ("anonymised", naming.STAND_IN)
    assert naming.read_one([(True, None), (False, "a vendor")]) == ("mixed", None)  # facts that disagree are shown as such, never picked between


async def test_the_permission_record_shows_naming_from_approved_facts_and_has_no_naming_field_of_its_own(api, db_session):
    _, mine = await _marketer(db_session)
    named, hidden, none = await _customer(db_session, "Named Co"), await _customer(db_session, "Hidden Co"), await _customer(db_session, "No Facts Co")
    await _fact(db_session, named)
    await _fact(db_session, hidden, named=False, stand_in="a UK payroll provider")
    await _fact(db_session, hidden, named=False, stand_in="a retired stand-in", status="retired")  # a retired fact is not read
    await db_session.commit()
    made = {}
    for label, account in (("named", named), ("hidden", hidden), ("none", none)):
        made[label] = (await api.post(URL, headers=mine, json={"account_id": str(account), "kind": "logo"})).json()
    assert (made["named"]["naming"], made["named"]["naming_name"]) == ("named", None)
    assert (made["hidden"]["naming"], made["hidden"]["naming_name"]) == ("anonymised", "a UK payroll provider")
    assert (made["none"]["naming"], made["none"]["naming_name"]) == ("unknown", None)
    detail = (await api.get(f"{URL}/{made['hidden']['id']}", headers=mine)).json()
    assert detail["naming"] == "anonymised" and detail["naming_name"] == "a UK payroll provider"
    ignored = await api.patch(f"{URL}/{made['hidden']['id']}", headers=mine, json={"naming": "named"})  # no second naming field: it cannot be written here
    assert ignored.json()["naming"] == "anonymised"


async def test_naming_is_for_marketing_only(api, db_session):
    _, mine = await _marketer(db_session)
    account = await _customer(db_session)
    made = (await api.post(URL, headers=mine, json={"account_id": str(account), "kind": "logo"})).json()
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        assert (await api.get(f"{URL}/{made['id']}", headers={**bearer(token_for(user, role)), **MARKETING})).status_code == 403, role


async def test_with_the_switch_off_no_permission_task_opens(db_session):
    await _customer(db_session)
    await db_session.commit()
    assert await permission_tasks.check(db_session) == (0, 0)
    assert await _mine(db_session, permission_tasks.RECORD_SOURCE) == []


async def test_a_new_customer_gets_one_record_permission_task_for_its_owner(db_session):
    owner = await make_user(db_session, role="ae")
    fresh = await _customer(db_session, "Fresh Co", days_ago=2, owner=owner)
    ownerless = await _customer(db_session, "Ownerless Co", days_ago=3)
    await _customer(db_session, "Old Co", days_ago=permission_tasks.LOOKBACK_DAYS + 20)  # history never floods the board
    await _switch(db_session)
    assert await permission_tasks.check(db_session) == (2, 0)
    rows = {r.entity_id: r for r in await _mine(db_session, permission_tasks.RECORD_SOURCE)}
    assert set(rows) == {fresh, ownerless}
    assert rows[fresh].assigned_to_id == owner and rows[fresh].workspace == "marketing" and rows[fresh].status == "open"
    assert rows[ownerless].assigned_to_id is None and "no owner" in rows[ownerless].description
    assert await permission_tasks.check(db_session) == (0, 0)  # once per customer


async def test_a_customer_with_a_permission_or_a_finished_task_is_left_alone(api, db_session):
    _, mine = await _marketer(db_session)
    has = await _customer(db_session, "Has Record Co")
    done = await _customer(db_session, "Done Task Co")
    await _switch(db_session)
    await api.post(URL, headers=mine, json={"account_id": str(has), "kind": "logo"})
    assert await permission_tasks.check(db_session) == (1, 0)
    await db_session.execute(tasks.update().where(tasks.c.entity_id == done).values(status="completed"))
    await db_session.commit()
    assert await permission_tasks.check(db_session) == (0, 0)  # a completed task is not raised again


async def test_the_keeper_gets_one_review_task_per_quarter_for_in_force_permissions_only(api, db_session):
    _, mine = await _marketer(db_session)
    keeper = await make_user(db_session, role="marketing")
    live, lapsed = await _customer(db_session, "Live Co", days_ago=200), await _customer(db_session, "Lapsed Co", days_ago=200)
    today = utc_now_naive().date()
    await api.post(URL, headers=mine, json={"account_id": str(live), "kind": "logo", **GRANT})
    made = (await api.post(URL, headers=mine, json={"account_id": str(lapsed), "kind": "logo", **GRANT})).json()
    await api.patch(f"{URL}/{made['id']}", headers=mine, json={"granted_on": (today - timedelta(days=60)).isoformat(), "expires_on": (today - timedelta(days=1)).isoformat()})
    await _switch(db_session, keeper=keeper)
    assert await permission_tasks.check(db_session) == (0, 1)  # only the permission in force; the lapsed one is not reviewed
    row = (await _mine(db_session, permission_tasks.REVIEW_SOURCE))[0]
    assert row.entity_id == live and row.assigned_to_id == keeper and permission_tasks.quarter(today) in row.title
    assert await permission_tasks.check(db_session) == (0, 0)  # not again inside the quarter
    assert permission_tasks.quarter(today + timedelta(days=100)) != permission_tasks.quarter(today)  # the next quarter has its own title, so its own task


async def test_a_sales_workspace_editor_never_sees_the_naming_fields(api, db_session):
    from tests.gtm.test_gtm_client_permissions_chain_sales import _sales_editors
    account = await _customer(db_session)
    for headers in await _sales_editors(db_session):
        got = (await api.post(URL, headers=headers, json={"account_id": str(account), "kind": "logo"})).json()
        assert "naming" not in got and "naming_name" not in got
        listed = (await api.get(URL, headers=headers)).json()
        assert listed and all("naming" not in row and "naming_name" not in row for row in listed)
