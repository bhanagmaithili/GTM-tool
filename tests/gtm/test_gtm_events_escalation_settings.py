"""Event deliverables T5: the overdue-item escalation settings. Shown and saved by the events card, read by the checklist_overdue ladder; the alert stays OFF. Sends nothing."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import select

from gtm.modules.alerts.catalog import BY_KEY
from gtm.modules.alerts.engine import due_alerts
from gtm.modules.alerts.models import AlertRuleRecord
from gtm.modules.events import checklist
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_events_foundation import new_event

URL = "/api/v2/events/escalation"


def body(marketing_first=(), marketing_last=(), sales_first=(), sales_last=(), owner=1, first=3, last=7):
    side = lambda a, b: {"first": [str(x) for x in a], "last": [str(x) for x in b]}  # noqa: E731
    return {
        "owner_after_days": owner,
        "first_after_days": first,
        "last_after_days": last,
        "marketing": side(marketing_first, marketing_last),
        "sales": side(sales_first, sales_last),
    }


async def admin(db_session):
    user = await make_user(db_session, role="admin")
    return user, bearer(token_for(user, role="admin"))


async def test_read_shows_catalog_defaults_nobody_named_and_the_alert_off(api, db_session):
    _, headers = await admin(db_session)
    got = (await api.get(URL, headers=headers)).json()
    assert got["alert_enabled"] is False and not BY_KEY["checklist_overdue"].starts_on
    assert (got["owner_after_days"], got["first_after_days"], got["last_after_days"]) == (1, 3, 7)
    assert got["marketing"] == {"first": [], "last": []} and got["sales"] == {"first": [], "last": []}


async def test_save_writes_the_alert_rules_own_settings_and_never_switches_it_on(api, db_session):
    user, headers = await admin(db_session)
    raghav, rakesh, john = (
        await make_user(db_session, role="marketing_head"),
        await make_user(db_session, role="ceo"),
        await make_user(db_session, role="sales_head"),
    )
    sent = body([raghav], [rakesh], [john], [rakesh], owner=2, first=4, last=9)
    saved = await api.put(URL, json=sent, headers=headers)
    assert saved.status_code == 200 and saved.json()["alert_enabled"] is False
    row = await db_session.get(AlertRuleRecord, "checklist_overdue")
    assert row.enabled is False and row.updated_by_id == user  # a missing row is created OFF
    assert row.settings["first_notify"] == [str(raghav)] and row.settings["last_notify"] == [str(rakesh)]
    assert row.settings["sales_first_notify"] == [str(john)] and row.settings["sales_last_notify"] == [str(rakesh)]
    assert (row.settings["owner_after_days"], row.settings["first_after_days"], row.settings["last_after_days"]) == (
        2,
        4,
        9,
    )
    got = (await api.get(URL, headers=headers)).json()
    assert (
        got["marketing"]["first"] == [str(raghav)]
        and got["sales"]["first"] == [str(john)]
        and got["last_after_days"] == 9
    )


async def test_saving_keeps_the_alert_on_when_an_admin_already_switched_it_on(api, db_session):
    _, headers = await admin(db_session)
    head = await make_user(db_session, role="marketing_head")
    rule = {"enabled": True, "settings": {}}
    assert (await api.put("/api/v2/alerts/rules/checklist_overdue", json=rule, headers=headers)).status_code == 200
    saved = await api.put(URL, json=body([head]), headers=headers)
    assert saved.json()["alert_enabled"] is True  # untouched, not switched either way
    assert (await db_session.get(AlertRuleRecord, "checklist_overdue")).enabled is True


async def test_validation(api, db_session):
    _, headers = await admin(db_session)
    person = await make_user(db_session, role="marketing")
    gone = await make_user(db_session, role="marketing")
    from gtm.platform.identity import UserRecord

    (await db_session.get(UserRecord, gone)).is_active = False
    await db_session.commit()
    assert (
        await api.put(URL, json=body(owner=5, first=3), headers=headers)
    ).status_code == 422  # first before the owner
    assert (await api.put(URL, json=body(first=7, last=7), headers=headers)).status_code == 422  # last not after first
    assert (await api.put(URL, json=body(last=181), headers=headers)).status_code == 422  # beyond the catalog's bound
    assert (await api.put(URL, json=body([gone]), headers=headers)).status_code == 422  # not an active teammate
    assert (
        await api.put(URL, json=body([person], [person]), headers=headers)
    ).status_code == 422  # same people twice adds no one
    crowd = [await make_user(db_session, role="marketing") for _ in range(9)]
    assert (await api.put(URL, json=body(crowd), headers=headers)).status_code == 422
    assert await db_session.get(AlertRuleRecord, "checklist_overdue") is None  # nothing was written by a refused save
    assert (await api.put(URL, json={"owner_after_days": 1}, headers=headers)).status_code == 422


async def test_save_needs_manage_sourcing_but_anyone_may_read(api, db_session):
    marketing = await make_user(db_session, role="marketing")
    headers = bearer(token_for(marketing, role="marketing"))
    assert (await api.get(URL, headers=headers)).status_code == 200
    assert (await api.put(URL, json=body(), headers=headers)).status_code == 403
    assert await db_session.get(AlertRuleRecord, "checklist_overdue") is None


async def test_the_ladder_reads_what_the_card_saved_and_stays_silent_while_off(api, db_session):
    user, headers = await admin(db_session)
    owner, head, boss, john = (
        await make_user(db_session, role="marketing"),
        await make_user(db_session, role="marketing_head"),
        await make_user(db_session, role="ceo"),
        await make_user(db_session, role="sales_head"),
    )
    event = await new_event(
        db_session, user, date_start=date.today() + timedelta(days=30), date_end=date.today() + timedelta(days=32)
    )
    await checklist.generate(db_session, event, datetime.utcnow())
    item = next(i for i in await checklist.items(db_session, event.id) if i.template_key == "travellers")
    await checklist.change(
        db_session, event, item.id, {"owner_id": owner, "due_date": date.today() - timedelta(days=5)}, datetime.utcnow()
    )
    assert (await api.put(URL, json=body([head], [boss], [john], [boss]), headers=headers)).status_code == 200
    mine = lambda alerts: {
        (a.user_id, a.dedup_key.rsplit(":", 1)[1])
        for a in alerts
        if a.kind == "checklist_overdue" and f":{item.id}:" in a.dedup_key
    }  # noqa: E731
    assert mine(await due_alerts(db_session)) == set()  # saved lists, alert still OFF: nobody is told
    assert (
        await api.put(
            "/api/v2/alerts/rules/checklist_overdue",
            json={"enabled": True, "settings": (await db_session.get(AlertRuleRecord, "checklist_overdue")).settings},
            headers=headers,
        )
    ).status_code == 200
    assert mine(await due_alerts(db_session)) == {
        (owner, "owner"),
        (head, "first"),
    }  # five days late: owner, then marketing's first step
    await checklist.change(db_session, event, item.id, {"owner_kind": "sales"}, datetime.utcnow())
    assert (john, "first") in mine(await due_alerts(db_session))
    rows = (await db_session.scalars(select(AlertRuleRecord.key))).all()
    assert rows == ["checklist_overdue"]
