"""Events accounts review (phases B and C): approving a group at once, the importer's split of what is in the list, and the in-app alert for approvers."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import func, select, update

from app.models.notification import Notification
from gtm.modules.alerts.catalog import BY_KEY
from gtm.modules.alerts.engine import due_alerts
from gtm.modules.events.accounts_models import EventAccountRecord, EventAccountReviewRecord, EventImportRecord
from tests.gtm.factories import insert_row, make_account, make_deal, make_prospect, make_user
from tests.gtm.test_gtm_events_accounts import NOW, make_event, who
from tests.gtm.test_gtm_events_accounts_review import url, user_with

NAMES = ("Cust Co", "Active Co", "Prospected Co", "Fresh Co", "Fresh Two", "Dnd Co", "Partner Co", "Held Co", "Zed Ltd", "Loose Co")


async def seed(db_session):
    """Accounts with a known mix. Everyone has an AE except Partner Co."""
    owner = await make_user(db_session, role="ae", name="Olive")

    async def acct(name, domain, **kw):
        return await make_account(db_session, name=name, domain=domain, assigned_to_id=kw.pop("owner", owner), **kw)

    customer = await acct("Cust Co", "cust.com")
    await make_deal(db_session, customer, name="Cust - Beacon", stage="closed_won", assigned_to_id=owner)
    active = await acct("Active Co", "active.com")
    await make_deal(db_session, active, name="Active - Beacon", stage="demo_done", assigned_to_id=owner)
    prospected = await acct("Prospected Co", "prospected.com")
    await make_prospect(db_session, prospected, first_name="Dee", last_name="Nc", email="dee@prospected.com", do_not_contact=True)
    await acct("Fresh Co", "fresh.com")
    await acct("Fresh Two", "fresh2.com")
    await acct("Dnd Co", "dnd.com", account_status="dnd")
    partner = await acct("Partner Co", "partner.com", owner=None)
    await insert_row(db_session, "company_workspace", company_id=partner, workspace="partner", status="prospecting")
    held = await acct("Held Co", "held.com")
    await insert_row(db_session, "account_holds", company_id=held, rep_user_id=owner, reason="other", comment="Waiting", created_at=NOW)
    paused = await acct("Paused Deal Co", "paused.com")
    await make_deal(db_session, paused, name="Paused - Beacon", stage="on_hold", assigned_to_id=owner)
    await acct("Cold Co", "cold.com", account_status="cold")
    return owner


def rows_of(*names):
    domains = {"Cust Co": "cust.com", "Active Co": "active.com", "Prospected Co": "prospected.com", "Fresh Co": "fresh.com", "Fresh Two": "fresh2.com", "Dnd Co": "dnd.com", "Partner Co": "partner.com", "Held Co": "held.com",
               "Zed Ltd": "zed.dev", "Loose Co": "cust.co", "Paused Deal Co": "paused.com", "Cold Co": "cold.com"}  # fmt: skip
    return [{"company": n, "domain": domains[n]} for n in names]


async def staged(api, db_session):
    _, token = await who(db_session)
    await seed(db_session)
    event = await make_event(db_session)
    names = ("Cust Co", "Active Co", "Prospected Co", "Fresh Co", "Fresh Two", "Dnd Co", "Partner Co", "Held Co", "Zed Ltd", "Loose Co")
    assert (await api.post(url(event, "/import"), json={"rows": rows_of(*names)}, headers=token)).status_code == 201
    by = {r.raw_name: r for r in (await db_session.scalars(select(EventAccountRecord).where(EventAccountRecord.event_id == event))).all()}
    return token, event, by


def group(queue, name):
    return next(g for g in queue["groups"] if g["group"] == name)


async def test_the_queue_counts_each_group_with_the_rows_that_can_be_approved_together(api, db_session):
    token, event, _ = await staged(api, db_session)
    queue = (await api.get(url(event, "/review?state=pending"), headers=token)).json()
    got = {g["group"]: (g["pending"], g["eligible"], g["flagged"]) for g in queue["groups"]}
    assert got["existing_customer"] == (1, 1, 0) and got["active_deal"] == (1, 1, 0)
    assert got["already_prospected"] == (2, 1, 1)  # Prospected Co (people who must not be contacted only tell) and Dnd Co (set aside, flagged)
    assert got["new_to_beacon"] == (6, 2, 4)  # Fresh x2 can go together; Partner-only, on hold, a loose-name match and an unmatched company need a look
    assert sum(g["pending"] for g in queue["groups"]) == queue["pending"] == 10
    ignored = (await api.get(url(event, "/review?state=ignored"), headers=token)).json()  # the counts always describe the waiting rows
    assert sum(g["pending"] for g in ignored["groups"]) == 10


async def test_bulk_approve_adds_only_the_eligible_rows_with_one_history_line_each(api, db_session):
    token, event, by = await staged(api, db_session)
    before = await db_session.scalar(select(func.count()).select_from(EventAccountReviewRecord))
    res = await api.post(url(event, "/review/approve-group"), json={"group": "new_to_beacon", "expected_count": 2, "comment": "Looks right"}, headers=token)
    assert res.status_code == 200, res.text
    done = res.json()
    assert done["approved"] == 2 and {s["row"] for s in done["skipped"]} == {str(by[n].id) for n in ("Partner Co", "Held Co", "Zed Ltd", "Loose Co")}
    assert {s["row"]: s["reason"] for s in done["skipped"]}[str(by["Partner Co"].id)] == "Partnerships-only account"
    ids = {n: r.id for n, r in by.items()}
    await db_session.commit()
    db_session.expire_all()
    states = {n: (await db_session.get(EventAccountRecord, i)).review_state for n, i in ids.items()}
    assert states["Fresh Co"] == states["Fresh Two"] == "approved"
    assert all(states[n] == "pending" for n in ("Partner Co", "Held Co", "Zed Ltd", "Loose Co", "Dnd Co", "Cust Co", "Prospected Co"))  # flagged rows and other groups are untouched
    lines = (await db_session.scalars(select(EventAccountReviewRecord).where(EventAccountReviewRecord.state == "approved"))).all()
    assert len(lines) == 2 and await db_session.scalar(select(func.count()).select_from(EventAccountReviewRecord)) == before + 2
    assert all(line.comment == "Bulk approved (group New to Beacon) Looks right" for line in lines)
    # A flagged row is still approved one by one (an unlinked one still can't be), and the list now holds the two.
    assert (await api.post(url(event, f"/{ids['Held Co']}/approve"), json={"comment": "Rep confirmed"}, headers=token)).status_code == 200
    assert (await api.post(url(event, f"/{ids['Zed Ltd']}/approve"), json={}, headers=token)).status_code == 422
    assert (await api.get(url(event), headers=token)).json()["total"] == 3


async def test_a_changed_count_answers_409_with_the_fresh_count_and_approves_nothing(api, db_session):
    token, event, by = await staged(api, db_session)
    stale = await api.post(url(event, "/review/approve-group"), json={"group": "new_to_beacon", "expected_count": 3}, headers=token)
    assert stale.status_code == 409 and stale.json()["eligible"] == 2
    assert await db_session.scalar(select(func.count()).select_from(EventAccountRecord).where(EventAccountRecord.event_id == event, EventAccountRecord.review_state == "approved")) == 0
    # Someone approves one meanwhile: the number the person saw is out of date.
    await api.post(url(event, f"/{by['Fresh Co'].id}/approve"), json={}, headers=token)
    again = await api.post(url(event, "/review/approve-group"), json={"group": "new_to_beacon", "expected_count": 2}, headers=token)
    assert again.status_code == 409 and again.json()["eligible"] == 1
    assert (await api.post(url(event, "/review/approve-group"), json={"group": "new_to_beacon", "expected_count": 1}, headers=token)).json()["approved"] == 1


async def test_only_approvers_can_approve_a_group_and_readers_see_the_counts(api, db_session):
    token, event, _ = await staged(api, db_session)
    body = {"group": "new_to_beacon", "expected_count": 2}
    for role in ("marketing", "marketing_head", "ae", "sdr"):
        _, headers = await user_with(db_session, role)
        res = await api.post(url(event, "/review/approve-group"), json=body, headers=headers)
        assert res.status_code == 403, role
        if role in ("marketing", "marketing_head"):  # they read the queue and its counts but can't decide
            queue = (await api.get(url(event, "/review"), headers=headers)).json()
            assert queue["can_approve"] is False and group(queue, "new_to_beacon")["eligible"] == 2
    _, granted = await user_with(db_session, "ae", grant=True)
    assert (await api.post(url(event, "/review/approve-group"), json=body, headers=granted)).json()["approved"] == 2
    assert (await api.post(url(event, "/review/approve-group"), json={"group": "existing_customer", "expected_count": 1}, headers=token)).json()["approved"] == 1  # an admin


async def test_the_import_preview_splits_what_is_in_the_list_and_writes_nothing(api, db_session):
    _, token = await who(db_session)
    await seed(db_session)
    event = await make_event(db_session)
    names = (*NAMES[:-1], "Paused Deal Co", "Cold Co", "Loose Co")
    before = [await db_session.scalar(select(func.count()).select_from(m)) for m in (EventAccountRecord, EventAccountReviewRecord, EventImportRecord)]
    res = await api.post(url(event, "/import/preview"), json={"rows": rows_of(*names)}, headers=token)
    assert res.status_code == 200, res.text
    split = res.json()["split"]
    assert split["considered"] == res.json()["will_add"] == 12 and split["matched"] == 10 and split["not_in_crm"] == 2
    groups = {g["key"]: g["count"] for g in split["groups"]}
    assert groups == {"not_in_crm": 2, "new_to_beacon": 4, "already_prospected": 4, "active_deal": 1, "existing_customer": 1} and sum(groups.values()) == split["considered"]  # exclusive: they add up
    flags = {f["key"]: f["count"] for f in split["flags"]}
    assert flags == {"set_aside": 1, "hold": 2, "cold": 1, "partner_only": 1, "people_stopped": 1, "no_owner": 3, "loose_match": 1}  # not exclusive: Held Co and Paused Deal Co both count as on hold
    after = [await db_session.scalar(select(func.count()).select_from(m)) for m in (EventAccountRecord, EventAccountReviewRecord, EventImportRecord)]
    assert after == before  # a dry run is read-only
    done = await api.post(url(event, "/import"), json={"rows": rows_of(*names)}, headers=token)
    assert done.json()["sent_to_review"] == 12 and done.json()["accounts_created"] == 0




async def test_the_alert_is_off_by_default_tells_approvers_only_once_a_day_and_clears(api, db_session):
    token, event, by = await staged(api, db_session)
    assert BY_KEY["event_accounts_review"].starts_on is False and BY_KEY["event_accounts_review"].on_event is False
    assert [a for a in await due_alerts(db_session, now=NOW) if a.kind == "event_accounts_review"] == []  # off until an admin switches it on
    granted, _ = await user_with(db_session, "ae", grant=True)
    others = [(await user_with(db_session, r))[0] for r in ("marketing", "marketing_head", "ae", "sdr")]
    assert (await api.put("/api/v2/alerts/rules/event_accounts_review", json={"enabled": True, "settings": {"notify": []}}, headers=token)).status_code == 200
    alerts = [a for a in await due_alerts(db_session, now=NOW) if a.kind == "event_accounts_review"]
    users = {a.user_id for a in alerts}
    assert granted in users and not users & set(others)  # admin-level people and the personal grant, nobody else
    assert users >= {granted} and len(alerts) == len(users)  # one per person for the event
    first = alerts[0]
    assert first.title.endswith("10 accounts waiting for your review") and first.payload["url"] == f"/events/{event}?tab=accounts" and first.payload["count"] == 10
    assert first.dedup_key == f"alert:event_accounts_review:{event}:{NOW.date().isoformat()}"  # one a day per event
    assert {a.dedup_key for a in await due_alerts(db_session, now=NOW) if a.kind == "event_accounts_review"} == {first.dedup_key}
    assert {a.dedup_key for a in await due_alerts(db_session, now=NOW + timedelta(days=1)) if a.kind == "event_accounts_review"} != {first.dedup_key}
    # An unread alert for the event is cleared once nothing waits.
    note = Notification(id=uuid.uuid4(), user_id=granted, type="event_accounts_review", title="t", body="b", action_payload={"event_id": str(event)}, dedup_key="x")
    db_session.add(note)
    await db_session.commit()
    assert [a for a in await due_alerts(db_session, now=NOW) if a.kind == "event_accounts_review"] and (await db_session.get(Notification, note.id)).read_at is None  # still waiting
    await db_session.execute(update(EventAccountRecord).where(EventAccountRecord.event_id == event).values(review_state="approved"))
    await db_session.commit()
    assert [a for a in await due_alerts(db_session, now=NOW) if a.kind == "event_accounts_review"] == []
    await db_session.refresh(note)
    assert note.read_at is not None  # marked in the run's own transaction; the delivery job commits it


async def test_the_alert_only_builds_in_app_alerts(api, db_session):
    """It returns Alert rows for the bell and nothing else: no email address, no chat target, and the rule has no field for either."""
    from gtm.modules.alerts.catalog import BY_KEY as rules

    assert [f.kind for f in rules["event_accounts_review"].fields] == ["people"]
    import gtm.modules.events.accounts_review_alert as module

    source = open(module.__file__).read().lower()
    assert "send_email" not in source and "gmail" not in source and "slack" not in source and "chat" not in source.replace("no chat", "")
