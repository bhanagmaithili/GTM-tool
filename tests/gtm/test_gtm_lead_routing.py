"""Lead routing and pickup (owner decisions, 2026-10-27): approvers, who gets a lead, working hours, and the reminders."""
from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text

from gtm.modules.intake import pickup
from gtm.modules.intake.hours import Schedule, add_working_hours
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_prospect, make_user, token_for

IST = ZoneInfo("Asia/Kolkata")
OFFICE = {"timezone": "Asia/Kolkata", "start": "09:00", "end": "18:00", "days": ["mon", "tue", "wed", "thu", "fri"]}


def ist(day: int, hour: int, minute: int = 0, month: int = 10) -> datetime:
    """A moment in IST (2026) as the naive UTC the classic columns hold."""
    return datetime(2026, month, day, hour, minute, tzinfo=IST).astimezone(UTC).replace(tzinfo=None)


def test_the_clock_runs_in_the_reps_hours_only():
    office = Schedule()
    assert add_working_hours(ist(30, 16), 4, office) == ist(2, 11, month=11)  # Friday 16:00: two hours Friday, two on Monday
    assert add_working_hours(ist(27, 7), 4, office) == ist(27, 13)  # before the day starts, it waits for 09:00
    night = Schedule(start=time(19), end=time(4))  # a US-hours shift worked from India
    assert add_working_hours(ist(27, 2), 4, night) == ist(27, 21)  # two hours left of Monday's shift, two of Tuesday's
    chicago = Schedule.parse({"timezone": "America/Chicago", "start": "09:00", "end": "17:00", "days": ["mon", "tue", "wed", "thu", "fri"]})
    saturday = datetime(2026, 10, 31, 12, tzinfo=ZoneInfo("America/Chicago")).astimezone(UTC).replace(tzinfo=None)
    monday = datetime(2026, 11, 2, 10, tzinfo=ZoneInfo("America/Chicago")).astimezone(UTC).replace(tzinfo=None)
    assert add_working_hours(saturday, 1, chicago) == monday


async def _routing(api, token: str, **fields) -> dict:
    body = {"approver_ids": [], "members": [], "default_hours": OFFICE, "us_countries": ["United States"], "pickup_hours": 4, "escalate_hours": 1,
            "pickup_rule_on": False, **fields}  # fmt: skip
    response = await api.put("/api/v2/intake/routing", json=body, headers=bearer(token))
    assert response.status_code == 200, response.text
    return response.json()


async def test_the_sales_head_sets_routing_and_the_approvers_work_the_inbox(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    annie = await make_user(db_session, role="marketing", name="Annie")
    mahesh = await make_user(db_session, role="sdr", name="Mahesh")
    priya = await make_user(db_session, role="sdr", name="Priya")
    assert (await api.get("/api/v2/intake/routing", headers=bearer(admin))).json()["pickup_rule_on"] is False
    ae = token_for(await make_user(db_session, role="ae"), "ae")
    assert (await api.put("/api/v2/intake/routing", json={}, headers=bearer(ae))).status_code in (403, 422)

    saved = await _routing(api, admin, approver_ids=[str(annie)], members=[{"user_id": str(mahesh), "covers": "us"}, {"user_id": str(priya)}, {"user_id": str(priya)}])
    assert [m["user_id"] for m in saved["members"]] == [str(mahesh), str(priya)]
    assert saved["next_up"] == {"us": str(mahesh), "outside_us": str(priya)}
    assert next(p for p in saved["people"] if p["id"] == str(annie))["is_admin"] is False

    lead = await insert_row(db_session, "inbound_leads", source="api", status="pending", email="ada@newco.example", first_name="Ada", domain="newco.example")
    other = token_for(await make_user(db_session, role="marketing"), "marketing")
    decision = {"status": "rejected", "reason": "Not our ICP"}
    assert (await api.post(f"/api/v2/intake/leads/{lead}/decision", json=decision, headers=bearer(other))).status_code == 403
    assert (await api.post(f"/api/v2/intake/leads/{lead}/decision", json=decision, headers=bearer(token_for(annie, "marketing")))).status_code == 204


async def test_a_lead_goes_to_whoever_works_the_account_else_round_the_rotation_by_the_accounts_country(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    mahesh = await make_user(db_session, role="sdr", name="Mahesh")
    priya = await make_user(db_session, role="sdr", name="Priya")
    ravi = await make_user(db_session, role="sdr", name="Ravi")
    await _routing(api, admin, members=[{"user_id": str(mahesh), "covers": "us"}, {"user_id": str(priya)}, {"user_id": str(ravi)}])
    owned = await make_account(db_session, name="Acme", domain="acme.example", sdr_id=ravi, region="United States")
    worked = await make_account(db_session, name="Globex", domain="globex.example", region="India")
    await make_prospect(db_session, worked, sdr_id=priya)
    await make_account(db_session, name="Initech", domain="initech.example", region="Germany")

    async def route(domain: str, country: str | None = None) -> dict:
        lead = await insert_row(db_session, "inbound_leads", source="api", status="pending", email=f"x@{domain}", first_name="X", domain=domain)
        query = f"?country={country}" if country else ""
        return {**(await api.get(f"/api/v2/intake/leads/{lead}/routing{query}", headers=bearer(admin))).json(), "lead": str(lead)}

    acme = await route("acme.example")
    assert (acme["reason"], acme["assignee"]["name"], acme["role"]) == ("works_account", "Ravi", "sdr")
    assert (await route("globex.example"))["assignee"]["name"] == "Priya"
    unknown = await route("newco.example")
    assert (unknown["reason"], unknown["assignee"]) == ("needs_location", None)

    us = await route("newco.example", "United States")
    assert (us["reason"], us["territory"], us["assignee"]["name"]) == ("rotation", "us", "Mahesh")
    accept = {"status": "accepted", "assignee_id": us["assignee"]["id"], "routing_reason": "rotation", "territory": "us"}
    assert (await api.post(f"/api/v2/intake/leads/{us['lead']}/decision", json=accept, headers=bearer(admin))).status_code == 204
    assert (await route("another.example", "United States"))["assignee"]["name"] == "Priya"

    germany = await route("initech.example", "United States")  # the account's own country wins over what the form said
    assert (germany["territory"], germany["assignee"]["name"]) == ("outside_us", "Priya")
    stored = (await db_session.execute(text("SELECT assigned_to_id, routing_reason FROM inbound_leads WHERE id = :id"), {"id": us["lead"]})).one()
    assert (str(stored[0]), stored[1]) == (us["assignee"]["id"], "rotation")


async def test_the_pickup_rule_reminds_the_rep_then_the_approvers(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    rep = await make_user(db_session, role="sdr", name="Priya", email="priya@beacon.test")
    annie = await make_user(db_session, role="marketing", name="Annie")
    assert await pickup.rules(db_session) is None  # off until the sales head switches it on
    await _routing(api, admin, approver_ids=[str(annie)], members=[{"user_id": str(rep)}], pickup_rule_on=True)
    rule = await pickup.rules(db_session)
    account = await make_account(db_session, name="Initech", lead_origin="marketing", sdr_id=rep)
    buyer = await make_prospect(db_session, account)
    assigned = ist(30, 16)  # a Friday, 16:00
    row = await insert_row(db_session, "marketing_assignment_reminders", company_id=account, user_id=rep, role="sdr", assigned_at=assigned,
                           remind_at=assigned + timedelta(hours=24), status="pending", created_at=assigned)  # fmt: skip

    assert await pickup.plan(db_session, rule, ist(2, 10, month=11)) == []  # Monday 10:00: an hour of working time left
    [remind] = await pickup.plan(db_session, rule, ist(2, 11, 30, month=11))
    assert remind.kind == "remind_rep" and [r[0] for r in remind.recipients] == [rep]
    subject, plain, html = pickup.message(remind, rule, "https://crm.example/accounts/x")
    assert subject == "Reach out to Initech: it's been 4 working hours" and "first call, email, LinkedIn or WhatsApp" in plain and "Open Initech" in html

    await db_session.execute(text("UPDATE marketing_assignment_reminders SET rep_reminded_at = :at WHERE id = :id"), {"at": ist(2, 11, 30, month=11), "id": row})
    assert await pickup.plan(db_session, rule, ist(2, 11, 45, month=11)) == []
    [alert] = await pickup.plan(db_session, rule, ist(2, 12, 5, month=11))
    assert alert.kind == "alert_approvers" and [r[0] for r in alert.recipients] == [annie]

    await add_activity(db_session, contact_id=buyer, type="note", created_by_id=rep, created_at=ist(2, 9, 30, month=11))
    assert (await pickup.plan(db_session, rule, ist(2, 12, 5, month=11)))[0].kind == "alert_approvers"  # a note isn't outreach
    await add_activity(db_session, contact_id=buyer, type="call", created_by_id=rep, created_at=ist(2, 9, 45, month=11))
    [done] = await pickup.plan(db_session, rule, ist(2, 12, 5, month=11))
    assert (done.kind, done.reason) == ("cancel", "picked_up")


async def test_the_inbox_says_who_works_it_named_approvers_and_whoever_has_the_permission(api, db_session):
    admin_id = await make_user(db_session, role="admin")
    admin = token_for(admin_id, "admin")
    casey = await make_user(db_session, role="marketing", name="Casey")  # named in routing, without the permission
    john = await make_user(db_session, role="sdr", name="John")  # given the permission, not named
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'approve_leads', true)"), {"u": john})
    other = token_for(await make_user(db_session, role="marketing"), "marketing")
    await _routing(api, admin, approver_ids=[str(casey)])

    async def can(token: str) -> bool:
        response = await api.get("/api/v2/intake/leads", headers=bearer(token))
        assert response.status_code == 200, response.text
        return response.json()["can_approve"]

    assert await can(token_for(casey, "marketing")) and await can(token_for(john, "sdr")) and await can(admin)
    assert not await can(other)
    assert not await can(token_for(casey, "marketing", impersonated_by=admin_id))  # viewing as someone is read-only


async def test_the_pickup_rule_files_its_reminders_as_lead_pickup_overdue(api, db_session, monkeypatch):
    from app.services import marketing_assignment_reminders as sender

    admin = token_for(await make_user(db_session, role="admin"), "admin")
    rep = await make_user(db_session, role="sdr", name="Priya", email="priya@beacon.test")
    await _routing(api, admin, members=[{"user_id": str(rep)}], pickup_rule_on=True)
    account = await make_account(db_session, name="Initech", lead_origin="marketing", sdr_id=rep)
    await make_prospect(db_session, account)
    assigned = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=5)
    await insert_row(db_session, "marketing_assignment_reminders", company_id=account, user_id=rep, role="sdr", assigned_at=assigned,
                     remind_at=assigned + timedelta(hours=24), status="pending", created_at=assigned)  # fmt: skip
    notes, mail = [], []

    async def notify(_session, **fields):
        notes.append(fields)

    async def send(*args, **_kwargs):
        mail.append(args)
        return True

    # Nothing leaves the test: no bell row or phone push, no email.
    monkeypatch.setattr(sender, "create_notification", notify)
    monkeypatch.setattr(sender, "_send_to_recipients", send)
    counts = await sender._send_by_pickup_rule(db_session, await pickup.rules(db_session), {"checked": 0, "sent": 0, "cancelled": 0, "retry": 0})
    assert [(n["type"], n["user_id"]) for n in notes] == [("lead_pickup_overdue", rep)] and counts["reminded"] == 1 and len(mail) == 1


async def test_the_rotation_skips_a_rep_who_has_left(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    gone = await make_user(db_session, role="sdr", name="Gone")
    priya = await make_user(db_session, role="sdr", name="Priya")
    ravi = await make_user(db_session, role="sdr", name="Ravi")
    await _routing(api, admin, members=[{"user_id": str(gone)}, {"user_id": str(priya)}, {"user_id": str(ravi)}])
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :id"), {"id": gone})

    async def route(domain: str) -> dict:
        lead = await insert_row(db_session, "inbound_leads", source="api", status="pending", email=f"x@{domain}", first_name="X", domain=domain)
        return {**(await api.get(f"/api/v2/intake/leads/{lead}/routing?country=Germany", headers=bearer(admin))).json(), "lead": str(lead)}

    first = await route("one.example")
    assert (first["reason"], first["assignee"]["name"]) == ("rotation", "Priya")  # Gone was first in the turn
    accept = {"status": "accepted", "assignee_id": first["assignee"]["id"], "routing_reason": "rotation", "territory": "outside_us"}
    assert (await api.post(f"/api/v2/intake/leads/{first['lead']}/decision", json=accept, headers=bearer(admin))).status_code == 204
    second = await route("two.example")
    assert second["assignee"]["name"] == "Ravi"
    await api.post(f"/api/v2/intake/leads/{second['lead']}/decision", json={**accept, "assignee_id": str(ravi)}, headers=bearer(admin))
    assert (await route("four.example"))["assignee"]["name"] == "Priya"  # round again, past Gone
    view = (await api.get("/api/v2/intake/routing", headers=bearer(admin))).json()
    assert view["next_up"]["outside_us"] == str(priya)


async def test_an_approver_decides_and_sets_the_side_of_a_lead_from_the_marketing_workspace_too(api, db_session):
    """The Marketing copy of the lead inbox offers these (they run as Sales), so the server must take them under X-Workspace: marketing, and still refuse a non-approver."""
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    annie = await make_user(db_session, role="marketing", name="Annie")
    other = await make_user(db_session, role="marketing", name="Other")
    for who in (annie, other):
        await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": who})
    await db_session.commit()
    await _routing(api, admin, approver_ids=[str(annie)])
    lead = await insert_row(db_session, "inbound_leads", source="api", status="pending", email="sheet@newco.example", first_name="Sheet", domain="newco.example")
    under = {"X-Workspace": "marketing"}
    inbox = await api.get("/api/v2/intake/leads?side=unclear", headers={**bearer(token_for(annie, "marketing")), **under})
    assert inbox.status_code == 200 and inbox.json()["can_approve"] is True
    assert (await api.get("/api/v2/intake/leads", headers={**bearer(token_for(other, "marketing")), **under})).json()["can_approve"] is False
    decision = {"status": "rejected", "reason": "Test row"}
    assert (await api.post(f"/api/v2/intake/leads/{lead}/decision", json=decision, headers={**bearer(token_for(other, "marketing")), **under})).status_code == 403
    assert (await api.post(f"/api/v2/intake/leads/{lead}/decision", json=decision, headers={**bearer(token_for(annie, "marketing")), **under})).status_code == 204
    side = {"side": "partnership", "motion": "M3"}
    lead2 = await insert_row(db_session, "inbound_leads", source="api", status="pending", email="side@newco.example", first_name="Side", domain="newco.example")
    assert (await api.post(f"/api/v2/intake/leads/{lead2}/side", json=side, headers={**bearer(token_for(other, "marketing")), **under})).status_code == 403
    assert (await api.post(f"/api/v2/intake/leads/{lead2}/side", json=side, headers={**bearer(token_for(annie, "marketing")), **under})).status_code == 204
