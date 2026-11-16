"""Events E3: ending an event lead, Convert to deal, and the 2-day hot-lead alert (bell only, off by default, one per lead)."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text, update

from app.models.notification import Notification
from gtm.modules.alerts import catalog
from gtm.modules.alerts.engine import due_alerts
from gtm.modules.deals.models import DealContactRecord, DealRecord
from gtm.modules.events import vocabulary as v
from gtm.modules.events.during_models import EventLeadDetailRecord
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord
from tests.gtm.factories import bearer, make_account, make_user, token_for
from tests.gtm.test_gtm_events_during import V1, an_event, body

T0 = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)


async def captured(api, db_session, event, token, *, at=T0, **fields) -> uuid.UUID:
    made = await api.post(f"{V1}/{event.id}/leads", json=body(**fields), headers=token)
    assert made.status_code == 201, made.text
    lead_id = uuid.UUID(made.json()["lead_id"])
    await db_session.execute(update(EventLeadDetailRecord).where(EventLeadDetailRecord.lead_id == lead_id).values(captured_at=at))
    await db_session.commit()
    return lead_id


async def alerts(db_session, now):
    return [a for a in await due_alerts(db_session, now=now) if a.kind == "event_hot_lead"]


async def switch(api, db_session, on: bool = True):
    admin = await make_user(db_session, role="admin")
    res = await api.put("/api/v2/alerts/rules/event_hot_lead", json={"enabled": on, "settings": {}}, headers=bearer(token_for(admin, "admin")))
    assert res.status_code == 200, res.text


async def history(db_session, lead_id) -> list[str]:
    return [e.summary for e in (await db_session.scalars(select(LeadActivityRecord).where(LeadActivityRecord.lead_id == lead_id, LeadActivityRecord.kind == "event_end_status").order_by(LeadActivityRecord.at))).all()]


# ---- end statuses ----------------------------------------------------------------------------------------------------------------------------------


async def configure_mql(db_session) -> None:
    """Production configures the Marketing Lead (MQL) stage (new_stage_18); the test database starts with the defaults."""
    stages = '[{"id": "new_stage_18", "label": "Marketing Lead (MQL)", "group": "active", "color": "#7c8cf0"}, {"id": "demo_done", "label": "DEMO DONE", "group": "active", "color": "#4f7ae0"}]'
    await db_session.execute(text("INSERT INTO workspace_settings (id, deal_stage_settings) VALUES (1, CAST(:s AS jsonb)) ON CONFLICT (id) DO UPDATE SET deal_stage_settings = CAST(:s AS jsonb)"), {"s": stages})
    await db_session.commit()

async def test_the_end_status_list_is_admin_editable_and_always_starts_with_converted(api, db_session):
    rep = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    assert (await api.get(f"{V1}/during/end-statuses", headers=rep)).json() == {"statuses": list(v.LEAD_END_STATUSES)}
    assert (await api.get(f"{V1}/config", headers=rep)).json()["lead_end_statuses"] == list(v.LEAD_END_STATUSES)
    assert (await api.put(f"{V1}/config", json={"lead_end_statuses": ["Lost"]}, headers=rep)).status_code == 403
    changed = await api.put(f"{V1}/config", json={"lead_end_statuses": ["lost to a competitor", " no   response ", "no response", "Converted to deal", ""]}, headers=admin)
    assert changed.status_code == 200 and changed.json()["lead_end_statuses"] == ["converted to deal", "lost to a competitor", "no response"]
    assert (await api.put(f"{V1}/config", json={"approval_mode": {}}, headers=admin)).json()["lead_end_statuses"] == ["converted to deal", "lost to a competitor", "no response"]  # other saves keep it


async def test_ending_a_lead_leaves_the_open_views_stays_under_the_filter_and_writes_history(api, db_session):
    rep = await make_user(db_session, role="ae")
    token = bearer(token_for(rep, "ae"))
    event = await an_event(db_session)
    keep = await captured(api, db_session, event, token, email="keep@northwind.example", name="Keep Me")
    gone = await captured(api, db_session, event, token)
    ended = await api.put(f"{V1}/{event.id}/leads/{gone}/end-status", json={"end_status": "Not Interested"}, headers=token)
    assert ended.status_code == 200 and ended.json()["end_status"] == "not interested" and ended.json()["outcome"] is None
    open_ids = {x["lead_id"] for x in (await api.get(f"{V1}/{event.id}/leads", headers=token)).json()}
    assert open_ids == {str(keep)}  # the working list
    assert {x["lead_id"] for x in (await api.get(f"{V1}/{event.id}/debrief", headers=token)).json()["leads"]} == {str(keep)}
    assert {x["lead_id"] for x in (await api.get(f"{V1}/{event.id}/captured-leads?show=ended", headers=token)).json()} == {str(gone)}
    assert {x["lead_id"] for x in (await api.get(f"{V1}/{event.id}/captured-leads", headers=token)).json()} == {str(keep), str(gone)}  # the Leads tab shows all and filters
    assert {x["lead_id"] for x in (await api.get(f"{V1}/{event.id}/captured-leads?show=open", headers=token)).json()} == {str(keep)}
    # The outcome (demo scheduled, cold, no show) is untouched and still settable beside an end status.
    assert (await api.put(f"{V1}/{event.id}/debrief/leads/{keep}", json={"outcome": "demo_scheduled"}, headers=token)).status_code == 200
    # History, a word outside the list, the converted word and reopening.
    assert (await api.put(f"{V1}/{event.id}/leads/{gone}/end-status", json={"end_status": "maybe"}, headers=token)).status_code == 422
    assert (await api.put(f"{V1}/{event.id}/leads/{gone}/end-status", json={"end_status": "converted to deal"}, headers=token)).status_code == 422
    again = await api.put(f"{V1}/{event.id}/leads/{gone}/end-status", json={"end_status": "not interested"}, headers=token)
    assert again.status_code == 200 and len(await history(db_session, gone)) == 1  # the same word writes nothing more
    reopened = await api.put(f"{V1}/{event.id}/leads/{gone}/end-status", json={"end_status": None}, headers=token)
    assert reopened.json()["end_status"] is None and reopened.json()["end_status_at"] is None
    lines = await history(db_session, gone)
    assert len(lines) == 2 and "not interested" in lines[0] and "reopened" in lines[1]
    assert {x["lead_id"] for x in (await api.get(f"{V1}/{event.id}/leads", headers=token)).json()} == {str(keep), str(gone)}


async def test_only_people_who_work_event_leads_may_end_or_convert(api, db_session):
    rep = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    event = await an_event(db_session)
    lead = await captured(api, db_session, event, rep)
    outsider = bearer(token_for(await make_user(db_session, role="finance"), "finance"))
    assert (await api.put(f"{V1}/{event.id}/leads/{lead}/end-status", json={"end_status": "closed"}, headers=outsider)).status_code == 403
    assert (await api.post(f"{V1}/{event.id}/leads/{lead}/convert", headers=outsider)).status_code == 403
    other = await an_event(db_session, name="Another event")
    assert (await api.put(f"{V1}/{other.id}/leads/{lead}/end-status", json={"end_status": "closed"}, headers=rep)).status_code == 404  # not a lead of that event


# ---- convert to deal ------------------------------------------------------------------------------------------------------------------------------

async def test_convert_makes_one_deal_for_the_account_ends_the_lead_and_twice_gives_the_same_deal(api, db_session):
    await configure_mql(db_session)
    owner = await make_user(db_session, role="ae", name="Olive")
    rep = bearer(token_for(await make_user(db_session, role="sdr"), "sdr"))
    account = await make_account(db_session, name="Northwind", domain="northwind.example", assigned_to_id=owner)
    event = await an_event(db_session)
    lead = await captured(api, db_session, event, rep)
    await db_session.execute(text("UPDATE inbound_leads SET prospect_id = NULL WHERE id = :i"), {"i": lead})
    listed = (await api.get(f"{V1}/{event.id}/leads", headers=rep)).json()[0]
    assert listed["convert_blocked"] is None and listed["account"]["id"] == str(account)
    before = await db_session.scalar(select(func.count()).select_from(DealRecord))
    first = await api.post(f"{V1}/{event.id}/leads/{lead}/convert", headers=rep)
    assert first.status_code == 200, first.text
    out = first.json()
    assert out["created"] is True and out["end_status"] == "converted to deal" and out["deal_name"] == "Northwind - Beacon"
    deal = await db_session.get(DealRecord, uuid.UUID(out["deal_id"]))
    assert (deal.company_id, deal.assigned_to_id, deal.workspace, deal.source, deal.stage) == (account, owner, "sales", "event", "new_stage_18")
    assert deal.is_marketing_lead is True  # analytics count it as Marketing-origin
    details = await db_session.get(EventLeadDetailRecord, lead)
    assert details.deal_id == deal.id and details.end_status == "converted to deal" and details.end_status_by_id is not None and details.end_status_at is not None
    second = await api.post(f"{V1}/{event.id}/leads/{lead}/convert", headers=rep)
    assert second.status_code == 200 and second.json()["deal_id"] == out["deal_id"] and second.json()["created"] is False
    assert await db_session.scalar(select(func.count()).select_from(DealRecord)) == before + 1  # no duplicate
    assert len(await history(db_session, lead)) == 1
    # It left the open list, shows under Ended, and can't be reopened or re-worded now that it has a deal.
    assert (await api.get(f"{V1}/{event.id}/leads", headers=rep)).json() == []
    ended = (await api.get(f"{V1}/{event.id}/captured-leads?show=ended", headers=rep)).json()
    assert ended[0]["deal_id"] == out["deal_id"] and ended[0]["end_status"] == "converted to deal"
    assert (await api.put(f"{V1}/{event.id}/leads/{lead}/end-status", json={"end_status": "closed"}, headers=rep)).status_code == 422
    # Nothing was sent: no outreach, no new account.
    assert await db_session.scalar(text("SELECT count(*) FROM companies")) == 1


async def test_convert_uses_the_accounts_open_deal_instead_of_a_second_one(api, db_session):
    from tests.gtm.factories import make_deal

    owner = await make_user(db_session, role="ae")
    rep = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    account = await make_account(db_session, name="Northwind", domain="northwind.example", assigned_to_id=owner)
    live = await make_deal(db_session, account, name="Northwind - Beacon", stage="demo_done", assigned_to_id=owner)
    event = await an_event(db_session)
    lead = await captured(api, db_session, event, rep)
    out = (await api.post(f"{V1}/{event.id}/leads/{lead}/convert", headers=rep)).json()
    assert out["deal_id"] == str(live) and out["created"] is False
    assert await db_session.scalar(select(func.count()).select_from(DealRecord).where(DealRecord.company_id == account)) == 1


async def test_convert_refuses_with_a_plain_reason_when_it_would_have_to_guess(api, db_session):
    rep = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    event = await an_event(db_session)
    nobody = await captured(api, db_session, event, rep, company="Unknown Ltd", email="x@unknown.example")
    listed = {x["lead_id"]: x for x in (await api.get(f"{V1}/{event.id}/leads", headers=rep)).json()}
    assert "isn't matched to a company" in listed[str(nobody)]["convert_blocked"]
    res = await api.post(f"{V1}/{event.id}/leads/{nobody}/convert", headers=rep)
    assert res.status_code == 422 and "no account to put a deal on" in res.json()["detail"]
    # A company nobody owns: the deal would have no owner, so it asks for one instead of choosing.
    await make_account(db_session, name="Orphan Co", domain="orphan.example")
    orphan = await captured(api, db_session, event, rep, company="Orphan Co", email="o@orphan.example")
    res = await api.post(f"{V1}/{event.id}/leads/{orphan}/convert", headers=rep)
    assert res.status_code == 422 and "no owner" in res.json()["detail"]
    assert await db_session.scalar(select(func.count()).select_from(DealRecord)) == 0
    for i in (nobody, orphan):
        row = await db_session.get(EventLeadDetailRecord, i)
        assert row.end_status is None and row.deal_id is None


async def test_convert_adds_the_person_as_a_stakeholder_when_the_lead_has_one(api, db_session):
    await configure_mql(db_session)
    owner = await make_user(db_session, role="ae")
    rep = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    account = await make_account(db_session, name="Northwind", domain="northwind.example", assigned_to_id=owner)
    from tests.gtm.factories import make_prospect

    person = await make_prospect(db_session, account, first_name="Cy", last_name="Foe", email="cy@northwind.example")
    event = await an_event(db_session)
    lead = await captured(api, db_session, event, rep)
    await db_session.execute(update(Lead).where(Lead.id == lead).values(prospect_id=person))
    await db_session.commit()
    out = (await api.post(f"{V1}/{event.id}/leads/{lead}/convert", headers=rep)).json()
    contacts = (await db_session.scalars(select(DealContactRecord).where(DealContactRecord.deal_id == uuid.UUID(out["deal_id"])))).all()
    assert [(c.contact_id, c.role) for c in contacts] == [(person, "Event lead")]


# ---- the 2-day hot-lead alert ---------------------------------------------------------------------------------------------------------------------

async def test_the_alert_ships_off_in_the_bell_only_and_capped_at_one_per_lead(api, db_session, monkeypatch):
    rule = catalog.BY_KEY["event_hot_lead"]
    assert rule.starts_on is False and rule.on_event is False and rule.push is False
    cap = await make_user(db_session, role="marketing")
    event = await an_event(db_session)
    lead = await captured(api, db_session, event, bearer(token_for(cap, "marketing")))
    assert await alerts(db_session, T0 + timedelta(days=5)) == []  # off until an admin switches it on
    await switch(api, db_session)
    assert await alerts(db_session, T0 + timedelta(days=2) - timedelta(seconds=1)) == []  # not yet
    due = await alerts(db_session, T0 + timedelta(days=2))  # exactly 2 days
    assert [(a.user_id, a.kind, a.dedup_key) for a in due] == [(cap, "event_hot_lead", f"alert:event_hot_lead:{lead}")]
    assert due[0].payload["lead_id"] == str(lead) and due[0].payload["url"] == f"/events/{event.id}?tab=leads"
    # Delivered through the hourly job: in the bell, never a push, and a second run makes no second alert.
    from tests.gtm.test_gtm_events_accounts_review_edge import run_job

    pushes = await run_job(monkeypatch, db_session, due)
    assert pushes == [] and await db_session.scalar(select(func.count()).select_from(Notification).where(Notification.type == "event_hot_lead")) == 1
    assert await alerts(db_session, T0 + timedelta(days=2, hours=1)) == []
    assert await alerts(db_session, T0 + timedelta(days=3)) == []


async def test_no_alert_for_a_lead_that_ended_has_a_demo_or_meeting_isnt_hot_or_is_old_and_the_switch_off_makes_none(api, db_session):
    owner = await make_user(db_session, role="ae")
    cap = await make_user(db_session, role="marketing")
    token = bearer(token_for(cap, "marketing"))
    account = await make_account(db_session, name="Northwind", domain="northwind.example", assigned_to_id=owner)
    event = await an_event(db_session)
    ended = await captured(api, db_session, event, token, email="e@one.example", company="One")
    await api.put(f"{V1}/{event.id}/leads/{ended}/end-status", json={"end_status": "no response"}, headers=token)
    demo = await captured(api, db_session, event, token, email="d@two.example", company="Two")
    await api.put(f"{V1}/{event.id}/debrief/leads/{demo}", json={"outcome": "demo_scheduled"}, headers=token)
    met = await captured(api, db_session, event, token, email="m@northwind.example")  # matched to Northwind
    await db_session.execute(text("INSERT INTO meetings (id, title, company_id, scheduled_at, status, is_internal, manually_linked, attendees, created_at, updated_at) VALUES (gen_random_uuid(), 'Demo', :c, :at, 'scheduled', false, false, '[]', :at, :at)"),
                             {"c": account, "at": (T0 + timedelta(days=1)).replace(tzinfo=None)})
    await captured(api, db_session, event, token, email="w@three.example", company="Three", rating="warm")
    await captured(api, db_session, event, token, email="o@four.example", company="Four", at=T0 - timedelta(days=30))  # too old to announce
    hot = await captured(api, db_session, event, token, email="h@five.example", company="Five")
    assert met  # (its meeting is what stops it)
    await switch(api, db_session)
    got = await alerts(db_session, T0 + timedelta(days=2))
    assert [a.dedup_key for a in got] == [f"alert:event_hot_lead:{hot}"]
    await switch(api, db_session, on=False)
    assert await alerts(db_session, T0 + timedelta(days=2)) == []  # switched off: none


async def test_the_alert_goes_to_the_owner_when_the_capturer_has_left_and_to_nobody_when_both_are_gone(api, db_session):
    cap = await make_user(db_session, role="marketing")
    event = await an_event(db_session)
    lead = await captured(api, db_session, event, bearer(token_for(cap, "marketing")))
    await switch(api, db_session)
    owner = await make_user(db_session, role="ae")
    await db_session.execute(update(Lead).where(Lead.id == lead).values(assigned_to_id=owner))
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :u"), {"u": cap})
    await db_session.commit()
    assert [a.user_id for a in await alerts(db_session, T0 + timedelta(days=2))] == [owner]
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :u"), {"u": owner})
    await db_session.commit()
    assert await alerts(db_session, T0 + timedelta(days=2)) == []


async def test_first_sheet_test_capture_a_hot_lead_see_the_alert_after_two_days_and_close_it(api, db_session):
    """The first sheet test (G-12): one hot test lead from the Marketing menu path, the alert at two days, then an end status."""
    marketing = await make_user(db_session, role="marketing", name="Mia")
    token = bearer(token_for(marketing, "marketing"))
    await make_account(db_session, name="Northwind", domain="northwind.example", assigned_to_id=await make_user(db_session, role="ae"))
    event = await an_event(db_session, name="Sheet Test Summit")
    await switch(api, db_session)
    lead = await captured(api, db_session, event, token, name="Test Lead", email="test.lead@northwind.example", rating="hot", note="TEST: hot lead for the first sheet test")
    assert await alerts(db_session, T0 + timedelta(days=1, hours=23)) == []
    [alert] = await alerts(db_session, T0 + timedelta(days=2))
    assert alert.user_id == marketing and "Test Lead" in alert.title and "Sheet Test Summit" in alert.title
    closed = await api.put(f"{V1}/{event.id}/leads/{lead}/end-status", json={"end_status": "closed"}, headers=token)
    assert closed.status_code == 200 and closed.json()["end_status"] == "closed"
    assert await alerts(db_session, T0 + timedelta(days=2)) == []  # ended: nothing more
    assert "closed" in (await history(db_session, lead))[0]


async def test_convert_says_so_when_the_mql_stage_is_not_configured_and_makes_no_deal(api, db_session):
    owner = await make_user(db_session, role="ae")
    rep = bearer(token_for(await make_user(db_session, role="ae"), "ae"))
    await make_account(db_session, name="Northwind", domain="northwind.example", assigned_to_id=owner)
    event = await an_event(db_session)
    lead = await captured(api, db_session, event, rep)
    stages = '[{"id": "discovery_scheduled", "label": "DISCOVERY SCHEDULED", "group": "active", "color": "#7c8cf0"}]'
    await db_session.execute(text("INSERT INTO workspace_settings (id, deal_stage_settings) VALUES (1, CAST(:s AS jsonb)) ON CONFLICT (id) DO UPDATE SET deal_stage_settings = CAST(:s AS jsonb)"), {"s": stages})
    await db_session.commit()
    out = await api.post(f"{V1}/{event.id}/leads/{lead}/convert", headers=rep)
    assert out.status_code == 422 and "Marketing Lead (MQL)" in out.text
    assert await db_session.scalar(select(func.count()).select_from(DealRecord)) == 0


async def test_marketing_roles_may_capture_and_the_alert_goes_to_the_capturer_not_the_leads_owner(api, db_session):
    from gtm.platform.identity import capabilities_for

    for role in ("marketing", "marketing_head"):
        assert "work_event_leads" in await capabilities_for(db_session, role)
    cap = await make_user(db_session, role="marketing")
    owner = await make_user(db_session, role="ae")
    event = await an_event(db_session)
    lead = await captured(api, db_session, event, bearer(token_for(cap, "marketing")))
    await db_session.execute(update(Lead).where(Lead.id == lead).values(assigned_to_id=owner))  # the lead is owned by an AE: still told to the capturer
    await db_session.commit()
    await switch(api, db_session)
    got = await alerts(db_session, T0 + timedelta(days=2))
    assert [(a.user_id, a.kind) for a in got] == [(cap, "event_hot_lead")]
