"""Events during the event (P5): phone capture, owner routing (OFF by default), expected guests, debrief, the two disabled Studio slots."""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select, text

from gtm.modules.events import during_agents as agents
from gtm.modules.events import during_capture as capture
from gtm.modules.events.during_models import EventBriefDraftRecord, EventDebriefSuggestionRecord, EventLeadDetailRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.intake import activity, automation
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord
from gtm.modules.sourcing import runs
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.platform.errors import Conflict
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

NOW = datetime(2026, 12, 1, 15, 0)
V1 = "/api/v2/events"


async def an_event(session, owner: uuid.UUID | None = None, name: str = "Gainsight Pulse London") -> EventRecord:
    today = date.today()
    event = EventRecord(id=uuid.uuid4(), name=name, date_start=today, date_end=today + timedelta(days=2), location="London", created_by_id=owner)
    session.add(event)
    await session.commit()
    return event


async def switch_on(api, admin_token) -> None:
    assert (await api.put(f"{V1}/during/settings", json={"owner_routing_on": True}, headers=admin_token)).status_code == 200


async def counts(session) -> tuple[int, int, int, int]:
    one = lambda t: session.scalar(text(f"SELECT count(*) FROM {t}"))  # noqa: E731
    return await one("companies"), await one("contacts"), await one("deals"), await one("sourcing_accounts")


def body(**fields):
    return {"name": "Cy Foe", "company": "Northwind", "title": "CCO", "email": "cy@northwind.example", "rating": "hot", "note": "Wants a demo of onboarding", **fields}


async def test_the_switch_ships_off_and_capture_creates_no_account_person_or_deal(api, db_session):
    rep = await make_user(db_session, role="ae")
    owner = await make_user(db_session, role="sdr", name="Owen")
    account = await make_account(db_session, name="Northwind", domain="northwind.example", sdr_id=owner)
    event = await an_event(db_session)
    await db_session.commit()
    before = await counts(db_session)
    token = bearer(token_for(rep, "ae"))
    assert (await api.get(f"{V1}/during/settings", headers=token)).json() == {"owner_routing_on": False}
    made = await api.post(f"{V1}/{event.id}/leads", json=body(), headers=token)
    assert made.status_code == 201, made.text
    out = made.json()
    assert out["status"] == "pending" and out["assigned_to"] is None and out["account"]["id"] == str(account) and out["account"]["owner"] == "Owen"
    assert await counts(db_session) == before
    lead = await db_session.get(Lead, uuid.UUID(out["lead_id"]))
    assert lead.channel == "events:Gainsight Pulse London" and lead.account_id == account
    details = await db_session.get(EventLeadDetailRecord, lead.id)
    assert details.rating == "hot" and details.captured_by_id == rep and details.event_id == event.id and details.source == "phone"
    kinds = {e.kind for e in (await db_session.scalars(select(LeadActivityRecord).where(LeadActivityRecord.lead_id == lead.id))).all()}
    assert {"arrived", "event_captured"} <= kinds and "assigned" not in kinds


async def test_with_the_switch_on_a_lead_goes_to_the_accounts_owner_not_the_rotation(api, db_session):
    admin = await make_user(db_session, role="admin")
    rep = await make_user(db_session, role="ae")
    sdr, ae, event_owner = await make_user(db_session, role="sdr", name="Sam"), await make_user(db_session, role="ae", name="Ada"), await make_user(db_session, role="marketing", name="Mia")
    await make_account(db_session, name="Northwind", domain="northwind.example", sdr_id=sdr, assigned_to_id=ae)
    await make_account(db_session, name="OnlyAE", domain="onlyae.example", assigned_to_id=ae)
    await make_account(db_session, name="Nobody Inc", domain="nobody.example")
    event = await an_event(db_session, owner=event_owner)
    await db_session.commit()
    await switch_on(api, bearer(token_for(admin, "admin")))
    token = bearer(token_for(rep, "ae"))
    before = await counts(db_session)
    first = (await api.post(f"{V1}/{event.id}/leads", json=body(), headers=token)).json()
    assert first["status"] == "marketing_lead" and first["assigned_to"] == "Sam" and first["routing"] == "event_account_owner"
    second = (await api.post(f"{V1}/{event.id}/leads", json=body(name="Ann Lee", company="OnlyAE", email="ann@onlyae.example"), headers=token)).json()
    assert second["assigned_to"] == "Ada"
    third = (await api.post(f"{V1}/{event.id}/leads", json=body(name="Bo Day", company="Nobody Inc", email="bo@nobody.example"), headers=token)).json()
    assert third["assigned_to"] == "Mia" and third["routing"] == "event_owner"
    fourth = (await api.post(f"{V1}/{event.id}/leads", json=body(name="New Person", company="Brand New Co", email="p@brandnew.example"), headers=token)).json()
    assert fourth["account"] is None and fourth["assigned_to"] == "Mia"
    assert await counts(db_session) == before  # no account, person, deal or Sales research row
    assert await db_session.scalar(select(func.count()).select_from(SourcingAccountRecord)) == before[3]
    lead = await db_session.get(Lead, uuid.UUID(first["lead_id"]))
    assert lead.assigned_to_id == sdr and lead.routing_reason == "event_account_owner"


async def test_an_open_deal_is_linked_and_no_second_deal_is_made(api, db_session):
    admin, rep = await make_user(db_session, role="admin"), await make_user(db_session, role="ae")
    ae = await make_user(db_session, role="ae", name="Ada")
    account = await make_account(db_session, name="Northwind", domain="northwind.example", assigned_to_id=ae)
    deal = await make_deal(db_session, account, stage="demo_done")
    event = await an_event(db_session)
    await db_session.commit()
    await switch_on(api, bearer(token_for(admin, "admin")))
    deals = await db_session.scalar(text("SELECT count(*) FROM deals"))
    out = (await api.post(f"{V1}/{event.id}/leads", json=body(), headers=bearer(token_for(rep, "ae")))).json()
    assert out["deal_linked"] is True and out["account"]["open_deal_id"] == str(deal) and out["assigned_to"] == "Ada"
    assert await db_session.scalar(text("SELECT count(*) FROM deals")) == deals
    assert (await db_session.get(EventLeadDetailRecord, uuid.UUID(out["lead_id"]))).deal_id == deal


async def test_a_history_failure_never_loses_the_lead(api, db_session, monkeypatch):
    rep = await make_user(db_session, role="ae")
    event = await an_event(db_session)
    await db_session.commit()

    def broken(*_a, **_k):
        raise RuntimeError("history is down")

    monkeypatch.setattr(activity, "add", broken)
    out = await api.post(f"{V1}/{event.id}/leads", json=body(), headers=bearer(token_for(rep, "ae")))
    assert out.status_code == 201, out.text
    assert await db_session.get(EventLeadDetailRecord, uuid.UUID(out.json()["lead_id"])) is not None


async def test_the_r21_settle_hook_uses_the_owner_and_skips_research_for_a_known_account(api, db_session):
    admin = await make_user(db_session, role="admin")
    ae = await make_user(db_session, role="ae", name="Ada")
    await make_account(db_session, name="Northwind", domain="northwind.example", assigned_to_id=ae)
    event = await an_event(db_session)
    lead = Lead(source="import", email="cy@northwind.example", first_name="Cy", last_name="Foe", company_name="Northwind", domain="northwind.example", status="pending", raw={}, received_at=datetime.now(UTC))
    db_session.add(lead)
    await db_session.flush()
    db_session.add(EventLeadDetailRecord(lead_id=lead.id, event_id=event.id, rating="warm"))
    await db_session.commit()
    cfg = await automation.load(db_session)
    # Switch off: the hook stands aside (the rotation path would run; with no rotation it ends "nobody").
    assert await capture.settle(db_session, lead, NOW) is None
    await switch_on(api, bearer(token_for(admin, "admin")))
    assert await automation.settle(db_session, lead, [], cfg, NOW) == "assigned"
    assert lead.assigned_to_id == ae and lead.routing_reason == "event_account_owner" and lead.status == "marketing_lead"
    assert await db_session.scalar(select(func.count()).select_from(SourcingAccountRecord)) == 0


async def test_touches_are_logged_on_the_lead_and_only_for_this_events_leads(api, db_session):
    rep = await make_user(db_session, role="ae", name="Rae")
    event, other = await an_event(db_session), await an_event(db_session, name="Other")
    token = bearer(token_for(rep, "ae"))
    lead_id = (await api.post(f"{V1}/{event.id}/leads", json=body(), headers=token)).json()["lead_id"]
    assert (await api.post(f"{V1}/{event.id}/leads/{lead_id}/touches", json={"kind": "dinner", "note": "Thursday 8pm"}, headers=token)).status_code == 204
    assert (await api.post(f"{V1}/{other.id}/leads/{lead_id}/touches", json={"kind": "coffee"}, headers=token)).status_code == 404
    line = await db_session.scalar(select(LeadActivityRecord).where(LeadActivityRecord.lead_id == uuid.UUID(lead_id), LeadActivityRecord.kind == "event_touch"))
    assert "invited them to dinner" in line.summary and line.actor_id == rep


async def test_expected_guests_for_the_booth_captain(api, db_session):
    rep, host = await make_user(db_session, role="marketing"), await make_user(db_session, role="ae", name="Hal")
    account = await make_account(db_session, name="Northwind", domain="northwind.example")
    event = await an_event(db_session)
    token = bearer(token_for(rep, "marketing"))
    at = datetime.now(UTC).replace(hour=10, minute=0, microsecond=0)
    made = await api.post(f"{V1}/{event.id}/guests", json={"person": "Cy Foe", "account_id": str(account), "host_user_id": str(host), "time": at.isoformat(), "gift": "Premium bag"}, headers=token)
    assert made.status_code == 201 and made.json()["host"] == "Hal" and made.json()["account_name"] == "Northwind"
    listed = (await api.get(f"{V1}/{event.id}/guests?day={date.today()}", headers=token)).json()
    assert [g["person"] for g in listed] == ["Cy Foe"]
    lead_id = (await api.post(f"{V1}/{event.id}/leads", json=body(), headers=token)).json()["lead_id"]
    done = await api.patch(f"{V1}/{event.id}/guests/{made.json()['id']}", json={"gift_given": True, "lead_id": lead_id}, headers=token)
    assert done.json()["gift_given"] is True and done.json()["attended"] is True and done.json()["lead_id"] == lead_id


async def test_debrief_edits_each_lead_in_one_place_and_writes_history(api, db_session):
    admin, rep = await make_user(db_session, role="admin"), await make_user(db_session, role="ae", name="Rae")
    event = await an_event(db_session)
    token = bearer(token_for(rep, "ae"))
    lead_id = (await api.post(f"{V1}/{event.id}/leads", json=body(rating="warm"), headers=token)).json()["lead_id"]
    view = (await api.get(f"{V1}/{event.id}/debrief", headers=token)).json()
    assert view["counts"]["total"] == 1 and view["counts"]["warm"] == 1 and view["agent_ready"] is False
    due = (date.today() + timedelta(days=2)).isoformat()
    edit = await api.put(f"{V1}/{event.id}/debrief/leads/{lead_id}", json={"rating": "hot", "next_step": "Send the demo link", "next_step_due": due, "outcome": "demo_scheduled"}, headers=token)
    row = edit.json()["leads"][0]
    assert row["rating"] == "hot" and row["next_step"] == "Send the demo link" and row["next_step_due"] == due and row["outcome"] == "demo_scheduled"
    line = await db_session.scalar(select(LeadActivityRecord).where(LeadActivityRecord.lead_id == uuid.UUID(lead_id), LeadActivityRecord.kind == "event_debrief"))
    assert "rating: warm to hot" in line.summary
    # Nobody owns the event or the account: it cannot be accepted by the debrief, and nothing changes.
    nope = await api.put(f"{V1}/{event.id}/debrief/leads/{lead_id}", json={"status": "marketing_lead"}, headers=token)
    assert nope.status_code == 422
    owner = await make_user(db_session, role="marketing", name="Mia")
    await db_session.execute(text("UPDATE events SET created_by_id = :o WHERE id = :e"), {"o": owner, "e": event.id})
    await db_session.commit()
    await db_session.refresh(event)
    ok = await api.put(f"{V1}/{event.id}/debrief/leads/{lead_id}", json={"status": "marketing_lead"}, headers=token)
    assert ok.status_code == 200, ok.text
    assert ok.json()["leads"][0]["status"] == "marketing_lead" and ok.json()["leads"][0]["assigned_to"] == "Mia"
    _ = admin


async def test_the_new_slots_ship_off_and_the_debrief_agent_only_proposes(db_session, api):
    slots = {s.key: s for s in (await db_session.scalars(select(StudioJobSlotRecord).where(StudioJobSlotRecord.key.in_(agents.SLOTS)))).all()}
    assert set(slots) == {"events.debrief", "events.brief_pack"} and all(s.kind == "agent" and not s.enabled and s.studio_id is None for s in slots.values())
    event = await an_event(db_session)
    with pytest.raises(Conflict):
        await agents.queue(db_session, agents.DEBRIEF, event, {}, NOW)
    rep = await make_user(db_session, role="ae")
    token = bearer(token_for(rep, "ae"))
    assert (await api.post(f"{V1}/{event.id}/debrief/run", json={}, headers=token)).status_code == 409
    lead_id = (await api.post(f"{V1}/{event.id}/leads", json=body(rating="warm"), headers=token)).json()["lead_id"]
    slot = slots["events.debrief"]
    slot.enabled, slot.studio_id = True, "agent-debrief"
    await db_session.commit()
    started = await api.post(f"{V1}/{event.id}/debrief/run", json={"transcript": "Cy wants a demo"}, headers=token)
    assert started.status_code == 202
    run = await db_session.get(StudioRunRecord, uuid.UUID(started.json()["run_id"]))
    payload = await runs._payload_for(db_session, run, NOW)  # noqa: SLF001
    import json

    sent = json.loads(payload["data"])
    assert sent["event_id"] == str(event.id) and sent["transcript"] == "Cy wants a demo" and sent["leads"][0] == {"lead_id": lead_id, "status": "pending", "rating": "warm", "note": "Wants a demo of onboarding"}
    out = {"leads": [{"lead_id": lead_id, "status": "demo_scheduled", "rating": "hot", "next_step": "Book the demo", "persona_to_pursue": "VP Support"}, {"lead_id": str(uuid.uuid4()), "rating": "hot"}]}
    await runs.finish(db_session, run, status="succeeded", output=out, error=None, now=NOW)
    await db_session.commit()
    details = await db_session.get(EventLeadDetailRecord, uuid.UUID(lead_id))
    await db_session.refresh(details)
    assert details.rating == "warm" and details.outcome is None  # proposed only
    suggestions = (await db_session.scalars(select(EventDebriefSuggestionRecord))).all()
    assert len(suggestions) == 1 and suggestions[0].status == "proposed" and suggestions[0].proposed["rating"] == "hot"
    shown = (await api.get(f"{V1}/{event.id}/debrief", headers=token)).json()["leads"][0]
    assert shown["suggestion"]["next_step"] == "Book the demo"
    applied = await api.post(f"{V1}/{event.id}/debrief/suggestions/{shown['suggestion_id']}/apply", headers=token)
    row = applied.json()["leads"][0]
    assert row["rating"] == "hot" and row["outcome"] == "demo_scheduled" and row["next_step"] == "Book the demo" and row["suggestion"] is None


async def test_the_brief_pack_is_stored_as_a_draft_and_nothing_is_sent(db_session, api):
    rep, traveller = await make_user(db_session, role="ae"), await make_user(db_session, role="ae", name="Bhavya")
    event = await an_event(db_session)
    slot = await db_session.get(StudioJobSlotRecord, agents.BRIEF_PACK)
    slot.enabled, slot.studio_id = True, "agent-brief"
    await db_session.commit()
    token = bearer(token_for(rep, "ae"))
    await api.post(f"{V1}/{event.id}/guests", json={"person": "Cy Foe", "time": datetime.now(UTC).isoformat()}, headers=token)
    started = await api.post(f"{V1}/{event.id}/brief-pack/run", json={"traveller_id": str(traveller)}, headers=token)
    run = await db_session.get(StudioRunRecord, uuid.UUID(started.json()["run_id"]))
    import json

    sent = json.loads((await runs._payload_for(db_session, run, NOW))["data"])  # noqa: SLF001
    assert sent["traveller"]["name"] == "Bhavya" and sent["expected_guests"][0]["person"] == "Cy Foe" and set(sent) >= {"event", "schedule", "booth", "logistics"}
    await runs.finish(db_session, run, status="succeeded", output={"sections": [{"title": "Schedule", "body": "Day 1"}, {"title": "", "body": "dropped"}]}, error=None, now=NOW)
    await db_session.commit()
    drafts = (await api.get(f"{V1}/{event.id}/brief-pack", headers=token)).json()
    assert len(drafts) == 1 and drafts[0]["status"] == "draft" and drafts[0]["traveller_name"] == "Bhavya" and drafts[0]["sections"] == [{"title": "Schedule", "body": "Day 1"}]
    assert await db_session.scalar(select(func.count()).select_from(EventBriefDraftRecord)) == 1


async def test_who_may_use_it_and_today_defaults_to_the_events_on(api, db_session):
    agency = await make_user(db_session, role="ae")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:u, 'work_event_leads', false)"), {"u": agency})
    marketing = await make_user(db_session, role="marketing")
    event = await an_event(db_session)
    old = EventRecord(id=uuid.uuid4(), name="Long ago", date_start=date(2026, 1, 5), date_end=date(2026, 1, 6))
    db_session.add(old)
    await db_session.commit()
    assert (await api.post(f"{V1}/{event.id}/leads", json=body(), headers=bearer(token_for(agency, "ae")))).status_code == 403
    today = (await api.get(f"{V1}/during/today", headers=bearer(token_for(marketing, "marketing")))).json()
    assert [e["name"] for e in today] == ["Gainsight Pulse London"]
    rep = await make_user(db_session, role="ae")
    assert (await api.put(f"{V1}/during/settings", json={"owner_routing_on": True}, headers=bearer(token_for(rep, "ae")))).status_code == 403


async def test_the_leads_tab_reads_this_events_leads_for_anyone_signed_in_but_not_partnerships(api, db_session):
    rep = await make_user(db_session, role="ae", name="Rae")
    reader = await make_user(db_session, role="marketing")
    event, other = await an_event(db_session), await an_event(db_session, name="Other")
    await api.post(f"{V1}/{event.id}/leads", json=body(rating="warm"), headers=bearer(token_for(rep, "ae")))
    await api.post(f"{V1}/{other.id}/leads", json=body(name="Else", email="else@example.com"), headers=bearer(token_for(rep, "ae")))
    seen = await api.get(f"{V1}/{event.id}/captured-leads", headers=bearer(token_for(reader, "marketing")))
    assert seen.status_code == 200
    assert [(x["name"], x["rating"], x["captured_by"]) for x in seen.json()] == [("Cy Foe", "warm", "Rae")]
    assert (await api.get(f"{V1}/{event.id}/captured-leads", headers={**bearer(token_for(reader, "marketing")), "X-Workspace": "partner"})).status_code in (403, 404)
    assert (await api.get(f"{V1}/{uuid.uuid4()}/captured-leads", headers=bearer(token_for(reader, "marketing")))).status_code == 404
    assert (await api.get(f"{V1}/{event.id}/captured-leads")).status_code == 401
