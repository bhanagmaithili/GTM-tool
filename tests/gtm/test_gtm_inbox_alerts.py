"""One inbox and the alert rules the Head of Sales sets (owner decisions, 2026-10-27)."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from gtm.modules.alerts.engine import due_alerts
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
    assert page["counts"] == {"action": 2, "updates": 1, "snoozed": 0}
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


async def test_only_admins_and_the_sales_head_switch_rules_on_and_every_rule_starts_off(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    john = await make_user(db_session, role="admin", name="John")
    ae = token_for(await make_user(db_session, role="ae"), "ae")
    rules = (await api.get("/api/v2/alerts/rules", headers=bearer(ae))).json()
    assert rules["can_edit"] is False and not any(r["enabled"] for r in rules["rules"])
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
                          ("deal_review_due", {"days": 30, "reviewers": [str(john)]}), ("meeting_follow_up_missing", {"after_hours": 24})):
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
