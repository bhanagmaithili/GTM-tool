"""One inbox and the alert rules the Head of Sales sets (owner decisions, 2026-10-27)."""
from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import text

from gtm.modules.alerts.engine import due_alerts
from gtm.modules.alerts.trends import falls
from gtm.modules.plan import service as plan_service
from gtm.modules.plan.calendar import add_business_days
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_user, token_for

ALL_CHECKS = {"vp_attended": True, "economic_buyer": True, "pain": True, "timeline": True, "roi": True}


def past_the_deadline() -> datetime:
    """A meeting day whose AE deadline (3 business days) has passed but whose cutoff (5) hasn't."""
    today = datetime.now(UTC).date()
    day = today - timedelta(days=1)
    while not (add_business_days(day, 3) < today <= add_business_days(day, 5)):
        day -= timedelta(days=1)
    return datetime.combine(day, datetime.min.time()).replace(hour=12)


def ago(**delta) -> datetime:
    return (datetime.now(UTC) - timedelta(**delta)).replace(tzinfo=None)


async def _note(db, user, kind: str, title: str, payload: dict | None = None, **columns) -> str:
    return str(await insert_row(db, "notifications", user_id=user, type=kind, title=title, action_payload=json.dumps(payload) if payload else None, **columns))


async def test_a_brief_opens_on_its_meeting_and_stays_filed_under_the_deal(api, db_session):
    me = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Acme", domain="acme.example")
    deal = await make_deal(db_session, account, name="Acme - Beacon")
    meeting = "ebe60d94-4eeb-4f0d-97d7-7c9fbcd7269a"
    new = await _note(db_session, me, "deal_brief_ready", "Brief ready", {"deal_id": str(deal), "meeting_id": meeting})
    old = await _note(db_session, me, "deal_brief_ready", "Brief ready, from before meetings were linked", {"deal_id": str(deal)})
    garbled = await _note(db_session, me, "deal_brief_ready", "Brief ready, with a bad id", {"deal_id": str(deal), "meeting_id": "not-an-id"})

    items = {item["id"]: item for item in (await api.get("/api/v2/inbox?box=action", headers=bearer(token_for(me, "ae")))).json()["items"]}

    assert items[new]["link"] == f"/meetings/{meeting}"
    assert items[old]["link"] == items[garbled]["link"] == f"/deals/{deal}"
    assert all(item["record"]["type"] == "deal" and item["record"]["id"] == str(deal) for item in items.values())


async def test_the_inbox_splits_what_needs_you_from_news_and_snoozes_and_finishes_items(api, db_session):
    me = await make_user(db_session, role="ae", name="Pravalika")
    other = token_for(await make_user(db_session, role="ae"), "ae")
    token = token_for(me, "ae")
    account = await make_account(db_session, name="Acme", domain="acme.example")
    deal = await make_deal(db_session, account, name="Acme - Beacon")
    due = await _note(db_session, me, "next_step_due", "Next step due on Acme", {"deal_id": str(deal), "url": f"/pipeline?deal={deal}"})
    urgent = await _note(db_session, me, "reply_received", "Priya replied")
    news = await _note(db_session, me, "records_added", "Morgan added 2 prospects")

    page = (await api.get("/api/v2/inbox?box=action", headers=bearer(token))).json()
    assert [i["id"] for i in page["items"]] == [urgent, due]  # urgent first
    item = page["items"][1]
    assert (item["record"]["type"], item["record"]["name"], item["link"]) == ("deal", "Acme - Beacon", f"/deals/{deal}")
    assert page["counts"] == {"action": 2, "updates": 1, "snoozed": 0, "expired": 0, "other_workspace": 0}
    assert [i["id"] for i in (await api.get("/api/v2/inbox?box=updates", headers=bearer(token))).json()["items"]] == [news]

    tomorrow = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    assert (await api.post(f"/api/v2/inbox/{due}/snooze", json={"until": tomorrow}, headers=bearer(other))).status_code == 404
    assert (await api.post(f"/api/v2/inbox/{due}/snooze", json={"until": tomorrow}, headers=bearer(token))).status_code == 204
    counts = (await api.get("/api/v2/inbox/counts", headers=bearer(token))).json()
    assert (counts["action"], counts["snoozed"]) == (1, 1)
    assert (await api.post(f"/api/v2/inbox/{urgent}/done", headers=bearer(token))).status_code == 204
    done = (await api.get("/api/v2/inbox?box=done", headers=bearer(token))).json()["items"]
    assert [i["id"] for i in done] == [urgent] and done[0]["done_at"]
    assert (await api.post(f"/api/v2/inbox/{urgent}/restore", headers=bearer(token))).status_code == 204
    assert (await api.post("/api/v2/inbox/read-all?box=updates", headers=bearer(token))).json()["updates"] == 0


async def test_needs_action_expires_after_two_weeks_and_shows_on_my_day_without_what_my_day_lists_itself(api, db_session):
    me, admin = await make_user(db_session, role="ae"), await make_user(db_session, role="admin")
    token = token_for(me, "ae")
    review = await _note(db_session, me, "deal_review_due", "Acme has sat in POC WIP for 30 days", created_at=ago(days=3))
    await _note(db_session, me, "next_step_due", "Next step due on Acme", created_at=ago(days=1))  # My day lists the deal itself
    await _note(db_session, me, "meeting_follow_up_missing", "Update Initech after the demo", created_at=ago(days=20))  # expired
    woke = await _note(db_session, me, "plan_watch", "Points under quota", created_at=ago(days=30), snoozed_until=ago(days=2))

    page = (await api.get("/api/v2/inbox?box=action", headers=bearer(token))).json()
    assert len(page["items"]) == 3 and page["counts"]["action"] == 3 and page["counts"]["expired"] == 1
    day = (await api.get("/api/v2/my-day?tz=UTC", headers=bearer(token))).json()
    assert [i["id"] for i in day["inbox"]] == [review, woke]
    # The inbox is private: an admin opening the day sees none of it.
    assert (await api.get(f"/api/v2/my-day?tz=UTC&person={me}", headers=bearer(token_for(admin, "admin")))).json()["inbox"] == []


async def test_the_meddpicc_reminder_opens_its_first_deal_to_work_down_the_list_and_my_day_shows_its_own_rows_instead(api, db_session):
    me = await make_user(db_session, role="ae")
    token = token_for(me, "ae")
    deal = await make_deal(db_session, await make_account(db_session, name="Acme", domain="acme.example"), name="Acme - Beacon")
    await _note(db_session, me, "meddpicc_pending", "MEDDPICC pending on 4 deals", {"deal_id": str(deal)})
    await _note(db_session, me, "meddpicc_request", "Ada asks to move Acme - Beacon to POC WIP", {"deal_id": str(deal)})
    page = (await api.get("/api/v2/inbox?box=action", headers=bearer(token))).json()
    links = {item["kind_label"]: item["link"] for item in page["items"]}
    assert links == {"MEDDPICC pending": f"/deals/{deal}?tab=meddpicc&pending=1", "Move to approve": f"/deals/{deal}?tab=meddpicc"}
    assert [item["kind_label"] for item in (await api.get("/api/v2/my-day?tz=UTC", headers=bearer(token))).json()["inbox"]] == ["Move to approve"]


async def test_only_admins_and_the_sales_head_switch_rules_on_and_only_replies_and_meddpicc_start_on(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    john = await make_user(db_session, role="admin", name="John")
    ae = token_for(await make_user(db_session, role="ae"), "ae")
    rules = (await api.get("/api/v2/alerts/rules", headers=bearer(ae))).json()
    assert rules["can_edit"] is False and {r["key"] for r in rules["rules"] if r["enabled"]} == {"reply_received", "meddpicc_pending"}
    assert {r["key"] for r in rules["rules"]} >= {"first_meeting_unmarked", "deal_review_due", "pipeline_coverage_low", "plan_watch"}
    body = {"enabled": True, "settings": {"remind_after_hours": 24, "escalate_to": [str(john)]}}
    assert (await api.put("/api/v2/alerts/rules/first_meeting_unmarked", json=body, headers=bearer(ae))).status_code == 403
    saved = (await api.put("/api/v2/alerts/rules/first_meeting_unmarked", json=body, headers=bearer(admin))).json()
    rule = next(r for r in saved["rules"] if r["key"] == "first_meeting_unmarked")
    assert rule["enabled"] is True and rule["settings"]["escalate_to"] == [str(john)]
    bad = {"enabled": True, "settings": {"remind_after_hours": 999}}
    assert (await api.put("/api/v2/alerts/rules/first_meeting_unmarked", json=bad, headers=bearer(admin))).status_code == 422


async def test_rules_find_unmarked_first_meetings_deals_due_for_review_and_meetings_not_written_up(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    john = await make_user(db_session, role="admin", name="John")
    ae = await make_user(db_session, role="ae", name="Bhavya")
    sdr = await make_user(db_session, role="sdr", name="Yash")
    account = await make_account(db_session, name="Globex", domain="globex.example", assigned_to_id=ae, sdr_id=sdr)
    deal = await make_deal(db_session, account, name="Globex - Beacon", stage="demo_done", assigned_to_id=ae, sdr_id=sdr)
    first = await insert_row(db_session, "meetings", title="Discovery", company_id=account, deal_id=deal, scheduled_at=past_the_deadline(), status="completed",
                             manually_linked=False)  # fmt: skip
    stuck = await make_deal(db_session, account, name="Globex expansion", stage="qualified_lead", assigned_to_id=ae, stage_entered_at=ago(days=32))
    await insert_row(db_session, "meetings", title="POC check-in", company_id=account, deal_id=stuck, scheduled_at=ago(days=2), status="completed",
                     meeting_type="poc", manually_linked=False)  # fmt: skip
    for key, settings in (("first_meeting_unmarked", {"remind_after_hours": 24, "escalate_to": [str(john)]}),
                          ("deal_review_due", {"reviewers": [str(john)]}), ("meeting_follow_up_missing", {"after_hours": 24})):
        assert (await api.put(f"/api/v2/alerts/rules/{key}", json={"enabled": True, "settings": settings}, headers=bearer(admin))).status_code == 200

    alerts = await due_alerts(db_session)
    by_key = {(a.kind, a.user_id) for a in alerts}
    assert ("first_meeting_unmarked", ae) in by_key  # the AE's reminder
    assert {("first_meeting_unmarked", john), ("first_meeting_unmarked", sdr)} <= by_key  # past the AE's deadline: John and the SDR
    old = await make_deal(db_session, account, name="Globex long stuck", stage="poc_wip", assigned_to_id=ae, stage_entered_at=ago(days=90))
    prospecting = await make_deal(db_session, account, name="Globex reprospect", stage="reprospect", assigned_to_id=ae, stage_entered_at=ago(days=32))
    alerts = await due_alerts(db_session)
    review = [a for a in alerts if a.kind == "deal_review_due"]
    # Only opportunities that crossed the line lately: not the long-stuck backlog, not prospecting stages.
    assert {a.payload["deal_id"] for a in review} == {str(stuck)} and str(old) and str(prospecting)
    assert {a.user_id for a in review} == {ae, john}
    assert next(a for a in review if a.user_id == john).task is not None and next(a for a in review if a.user_id == ae).task is None
    assert any(a.kind == "meeting_follow_up_missing" and a.user_id == ae and a.payload == {"deal_id": str(stuck)} for a in alerts)
    # Marking the meeting ends its reminders.
    mark = {"outcome": "not_qualified"}
    assert (await api.put(f"/api/v2/plan/meetings/{first}", json=mark, headers=bearer(admin))).status_code == 200
    assert not [a for a in await due_alerts(db_session) if a.kind == "first_meeting_unmarked"]


def test_every_alert_rule_has_an_inbox_kind_and_retired_kinds_still_label_old_rows():
    from gtm.modules.alerts.catalog import RULES
    from gtm.modules.inbox.kinds import KINDS, RETIRED, kind_of, kinds_in

    assert {rule.key for rule in RULES} <= set(KINDS)  # a new rule can't land in the inbox unlabelled
    assert not set(KINDS) & set(RETIRED) and {"lead_pickup_overdue", "reply_received"} <= set(KINDS) and "email_opened" in RETIRED
    assert kind_of("reply_received").label == "Reply" and "reply_received" in kinds_in("action")  # an old row reads as it did
    assert kind_of("something_new").box == "updates"


async def test_approvers_hear_once_about_each_lead_nobody_has_decided(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    annie = await make_user(db_session, role="marketing", name="Annie")
    raghav = await make_user(db_session, role="marketing", name="Raghav")
    john = await make_user(db_session, role="sdr", name="John")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'approve_leads', true)"), {"u": john})
    hours = {"timezone": "Asia/Kolkata", "start": "09:00", "end": "18:00", "days": ["mon", "tue", "wed", "thu", "fri"]}
    routing = {"approver_ids": [str(annie)], "members": [], "default_hours": hours, "us_countries": ["United States"], "pickup_hours": 4,
               "escalate_hours": 1, "pickup_rule_on": False}  # fmt: skip
    assert (await api.put("/api/v2/intake/routing", json=routing, headers=bearer(admin))).status_code == 200

    def received(**delta) -> datetime:
        return datetime.now(UTC) - timedelta(**delta)

    waiting = await insert_row(db_session, "inbound_leads", source="api", status="pending", email="ada@analytical.example", first_name="Ada",
                               last_name="Lovelace", company_name="Analytical", form="Demo request", received_at=received(hours=3))  # fmt: skip
    await insert_row(db_session, "inbound_leads", source="api", status="pending", email="new@x.example", received_at=received(minutes=10))  # not long enough yet
    await insert_row(db_session, "inbound_leads", source="import", status="pending", email="list@x.example", received_at=received(hours=3))  # an approver imported it
    await insert_row(db_session, "inbound_leads", source="api", status="accepted", email="done@x.example", received_at=received(hours=3))
    await insert_row(db_session, "inbound_leads", source="api", status="pending", email="old@x.example", received_at=received(days=10))  # before the rule's week
    assert not [a for a in await due_alerts(db_session) if a.kind == "lead_waiting"]  # off until switched on

    rule = {"enabled": True, "settings": {"after_hours": 1, "notify": [str(raghav)]}}
    assert (await api.put("/api/v2/alerts/rules/lead_waiting", json=rule, headers=bearer(admin))).status_code == 200
    alerts = [a for a in await due_alerts(db_session) if a.kind == "lead_waiting"]
    assert {a.user_id for a in alerts} == {annie, raghav}  # the named approver and who's also told; John only approves
    assert {a.dedup_key for a in alerts} == {f"alert:lead_waiting:{waiting}"}  # each lead is told once
    assert alerts[0].title == "Lead waiting: Ada Lovelace (Analytical)" and "3 hours ago from Demo request" in alerts[0].body
    assert alerts[0].payload == {"url": "/marketing-inbound/inbox"}

    routing["approver_ids"] = []
    assert (await api.put("/api/v2/intake/routing", json=routing, headers=bearer(admin))).status_code == 200
    assert {a.user_id for a in await due_alerts(db_session) if a.kind == "lead_waiting"} == {john, raghav}  # nobody named: whoever has the permission

    note = await _note(db_session, annie, "lead_waiting", alerts[0].title, alerts[0].payload)
    item = next(i for i in (await api.get("/api/v2/inbox?box=action", headers=bearer(token_for(annie, "marketing")))).json()["items"] if i["id"] == note)
    assert (item["kind_label"], item["priority"], item["link"]) == ("Lead waiting", "urgent", "/marketing-inbound/inbox")


async def test_the_deal_review_waits_as_long_as_the_sales_plan_says(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae = await make_user(db_session, role="ae", name="Bhavya")
    account = await make_account(db_session, name="Initech", domain="initech.example", assigned_to_id=ae)
    deal = await make_deal(db_session, account, name="Initech - Beacon", stage="qualified_lead", assigned_to_id=ae, stage_entered_at=ago(days=22))
    assert (await api.put("/api/v2/alerts/rules/deal_review_due", json={"enabled": True, "settings": {}}, headers=bearer(admin))).status_code == 200
    assert not [a for a in await due_alerts(db_session) if a.kind == "deal_review_due"]  # 22 days is under the plan's 30

    plan = (await api.get("/api/v2/plan/settings", headers=bearer(admin))).json()["settings"]
    body = {"settings": {**plan, "stall_days": 20}, "effective_from": (date.today() - timedelta(days=1)).isoformat(), "note": "Review sooner"}
    assert (await api.put("/api/v2/plan/settings", json=body, headers=bearer(admin))).status_code == 200
    assert {a.payload["deal_id"] for a in await due_alerts(db_session) if a.kind == "deal_review_due"} == {str(deal)}
    rule = next(r for r in (await api.get("/api/v2/alerts/rules", headers=bearer(admin))).json()["rules"] if r["key"] == "deal_review_due")
    assert "for 20 days" in rule["description"] and [f["key"] for f in rule["fields"]] == ["catch_up_days", "reviewers"]


def test_a_team_measure_falls_only_by_the_set_share_from_enough_to_compare():
    before, now = {"meetings": 122, "calls": 400, "connected": 8}, {"meetings": 72, "calls": 380, "connected": 2}
    assert falls(now, before, 25) == ["Client meetings: 72 in the last four weeks, down 41% from 122 in the four before"]  # 8 connects is too few
    assert falls(now, before, 50) == []


async def test_the_team_hears_once_a_week_when_meetings_fall(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    john = await make_user(db_session, role="admin", name="John")
    ctx, _ = await plan_service.context(db_session)
    local = datetime.now(ctx.tz)
    monday = datetime.combine(local.date() - timedelta(days=local.weekday()), datetime.min.time(), tzinfo=ctx.tz)
    now = (monday + timedelta(hours=10)).astimezone(UTC)
    week_start = monday.astimezone(UTC).replace(tzinfo=None)
    account = await make_account(db_session, name="Prospect Co")
    for i in range(20):  # five and six weeks back: the four weeks before
        await insert_row(db_session, "meetings", title=f"Demo {i}", scheduled_at=week_start - timedelta(days=33, hours=i), status="scheduled", company_id=account,
                         is_internal=False, external_source="google_calendar", manually_linked=False)  # fmt: skip
    for i in range(6):  # the last four weeks, plus a tl;dv copy, a cancelled one, an internal one and one with no account that don't count
        await insert_row(db_session, "meetings", title=f"Call {i}", scheduled_at=week_start - timedelta(days=10, hours=i), status="completed", company_id=account,
                         is_internal=False, external_source="google_calendar", manually_linked=False)  # fmt: skip
    for source, status, internal, linked in (("tldv", "completed", False, account), ("google_calendar", "cancelled", False, account), ("google_calendar", "scheduled", True, account), ("google_calendar", "completed", False, None)):
        await insert_row(db_session, "meetings", title="Not counted", scheduled_at=week_start - timedelta(days=9), status=status, company_id=linked,
                         is_internal=internal, external_source=source, manually_linked=False)  # fmt: skip
    body = {"enabled": True, "settings": {"weekday": 0, "drop_percent": 25, "notify": [str(john)]}}
    assert (await api.put("/api/v2/alerts/rules/team_activity_drop", json=body, headers=bearer(admin))).status_code == 200

    alerts = [a for a in await due_alerts(db_session, now) if a.kind == "team_activity_drop"]
    assert [a.user_id for a in alerts] == [john] and alerts[0].payload == {"url": "/sales-analytics"}
    assert alerts[0].body.startswith("Client meetings: 6 in the last four weeks, down 70% from 20 in the four before.")
    assert not [a for a in await due_alerts(db_session, now + timedelta(days=1)) if a.kind == "team_activity_drop"]  # Mondays only


def _migration_174():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "174_retired_alerts_done.py"
    spec = importlib.util.spec_from_file_location("migration_174", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


async def test_items_of_retired_kinds_move_to_done_and_nothing_else_does(api, db_session):
    from gtm.modules.inbox.kinds import RETIRED

    migration = _migration_174()
    assert set(migration.RETIRED) == set(RETIRED)  # the frozen list is every retired kind
    me = await make_user(db_session, role="ae")
    old = await _note(db_session, me, "hot_prospect", "Hot prospect: Ada")
    # Before the migration's frozen date, whenever this runs.
    read = await _note(db_session, me, "stale_deal", "Gone quiet", read_at=migration.DONE_AT - timedelta(days=3))
    finished = await _note(db_session, me, "at_risk", "At risk", dismissed_at=migration.DONE_AT - timedelta(days=9))
    live = await _note(db_session, me, "next_step_due", "Next step due")
    await db_session.execute(migration.CLOSE, migration.PARAMS)
    rows = {str(r.id): r for r in (await db_session.execute(text("select id, dismissed_at, read_at from notifications where user_id = :u"), {"u": me}))}
    done = migration.DONE_AT
    assert rows[old].dismissed_at == done and rows[old].read_at == done
    assert rows[read].dismissed_at == done and rows[read].read_at < done  # already read: when they read it stays
    assert rows[finished].dismissed_at < done and rows[live].dismissed_at is None  # done before, or still sent: untouched
    await db_session.execute(migration.REOPEN, migration.PARAMS)
    reopened = {str(r.id): r.dismissed_at for r in (await db_session.execute(text("select id, dismissed_at from notifications where user_id = :u"), {"u": me}))}
    assert reopened[old] is None and reopened[read] is None and reopened[finished] is not None
