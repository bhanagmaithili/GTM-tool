"""Lead automation (R21 release 3): qualification on arrival, the SDR hand-out by territory, the location lookup, Not a fit and overturn. All switches ship off."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text

from gtm.modules.intake import activity, automation, location, qualify_leads, territory
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.auth import Actor
from tests.gtm.factories import bearer, make_user, token_for

OFFICE = {"timezone": "Asia/Kolkata", "start": "09:00", "end": "18:00", "days": ["mon", "tue", "wed", "thu", "fri"]}
NOW = datetime(2026, 11, 14, 15, 0)  # naive UTC, as the tick has it


async def _team(api, db_session):
    admin_id = await make_user(db_session, role="admin", name="Annie Admin")
    us1, us2 = await make_user(db_session, role="sdr", name="Mahesh"), await make_user(db_session, role="sdr", name="Will")
    abroad = await make_user(db_session, role="sdr", name="Dyuthith")
    body = {"approver_ids": [str(admin_id)], "default_hours": OFFICE, "us_countries": ["United States"], "pickup_hours": 4, "escalate_hours": 1, "pickup_rule_on": False,
            "members": [{"user_id": str(us1), "covers": "us"}, {"user_id": str(us2), "covers": "us"}, {"user_id": str(abroad), "covers": "outside_us"}]}  # fmt: skip
    assert (await api.put("/api/v2/intake/routing", json=body, headers=bearer(token_for(admin_id, "admin")))).status_code == 200
    return admin_id, token_for(admin_id, "admin"), {"us1": us1, "us2": us2, "abroad": abroad}


async def _slot(db_session, key: str, on: bool = True):
    slot = await db_session.get(StudioJobSlotRecord, key)
    slot.enabled, slot.kind, slot.studio_id = on, "agent", "agent-x"
    await db_session.flush()


async def _lead(db_session, email: str, *, domain: str = "northwind.example", country: str | None = None, received: datetime | None = None) -> Lead:
    lead = Lead(source="api", email=email, first_name="Cy", last_name="Foe", company_name="Northwind", domain=domain, title="CFO", country=country, status="pending", raw={}, received_at=received or datetime(2026, 12, 1, 15, 0, tzinfo=UTC))
    db_session.add(lead)
    await db_session.flush()
    activity.add(db_session, lead.id, "arrived", "Arrived")
    await db_session.commit()
    return lead


async def _switch(db_session, admin_id, **values):
    cfg = await automation.load(db_session)
    actor = Actor(user_id=admin_id, email="a@beacon.li", name="Annie Admin", role="admin")
    from gtm.modules.intake.schemas import AutomationChange

    await automation.save(db_session, actor, AutomationChange(**values))
    return cfg


def test_territory_follows_the_form_then_the_arrival_hour():
    us = ["United States"]
    assert territory.from_form("USA", {}, us)[0] == "us" and territory.from_form("India", {}, us)[0] == "outside_us"
    assert territory.from_form(None, {"timezone": "America/Chicago"}, us)[0] == "us" and territory.from_form(None, {"timezone": "Europe/London"}, us)[0] == "outside_us"
    assert territory.from_form(None, {}, us) is None and territory.from_code("us") == "us" and territory.from_code("GB") == "outside_us" and territory.from_code("") is None
    assert territory.from_arrival(datetime(2026, 11, 14, 20)) == "us" and territory.from_arrival(datetime(2026, 11, 14, 1)) == "us"  # US day, and the late US evening
    assert territory.from_arrival(datetime(2026, 11, 14, 13)) == "us"  # the hour both teams work goes to the US rotation
    assert territory.from_arrival(datetime(2026, 11, 14, 6)) == "outside_us"  # India / GMT day and the US night


async def test_everything_ships_off_and_a_tick_touches_no_lead(api, db_session):
    admin_id, _, _ = await _team(api, db_session)
    lead = await _lead(db_session, "cy@northwind.example")
    cfg = await automation.load(db_session)
    assert (cfg.qualify_on, cfg.location_on, cfg.auto_accept_on, cfg.chat_post_on) == (False, False, False, False) and (cfg.exa_daily_cap, cfg.exa_alert_at) == (100, 80)
    assert await automation.tick(db_session, NOW) == 0
    assert (await db_session.scalar(select(Lead.status).where(Lead.id == lead.id))) == "pending" and not (await db_session.scalars(select(StudioRunRecord))).all()


async def test_qualification_is_sent_only_for_leads_after_the_switch_and_a_fit_lead_goes_to_the_territory_rotation(api, db_session):
    admin_id, token, sdr = await _team(api, db_session)
    old = await _lead(db_session, "old@old.example", domain="old.example", received=datetime(2026, 11, 1, tzinfo=UTC))
    await _slot(db_session, "marketing.qualify")
    await _switch(db_session, admin_id, qualify_on=True, auto_accept_on=True)
    us, uk, nothing = await _lead(db_session, "a@northwind.example", country="United States"), await _lead(db_session, "b@harbor.example", domain="harbor.example", country="United Kingdom"), await _lead(db_session, "c@gmail.example", domain="")
    assert await automation.tick(db_session, NOW) == 2  # the two with a company web address; the old one and the one with no domain are not sent
    run = (await db_session.scalars(select(StudioRunRecord))).one()
    assert sorted(run.request["lead_ids"]) == sorted([str(us.id), str(uk.id)]) and str(old.id) not in run.request["lead_ids"]
    payload = await qualify_leads.build(db_session, run)
    assert {item["domain"] for item in payload["accounts"]} == {"northwind.example", "harbor.example"} and payload["accounts"][0]["past_context"]["lead"]["source"] == "marketing"
    # The agent answers: Northwind a Target, Harbor a Non-target.

    await qualify_leads.end(db_session, run, status="succeeded", now=NOW, error=None, output={"accounts": [{"domain": "northwind.example", "verdict": "Target", "tier": "A", "reason": "Fits"}], "others": [{"domain": "harbor.example", "verdict": "Non-target", "reason": "Too small"}]})
    await db_session.commit()
    assert await automation.tick(db_session, NOW) >= 1
    await db_session.refresh(us)
    await db_session.refresh(uk)
    assert (us.status, us.assigned_to_id, us.routing_reason) == ("marketing_lead", sdr["us1"], "rotation")
    assert (uk.status, uk.reason) == ("not_a_fit", "Too small") and uk.assigned_to_id is None
    kinds = [e.kind for e in await activity.history(db_session, us.id)]
    assert sorted(kinds) == sorted(["arrived", "qualification_sent", "qualification_run", "fit", "assigned", "research_started"])
    # The next US fit lead takes the next person in the rotation.
    again = await _lead(db_session, "d@acme.example", domain="acme.example", country="USA")
    await automation.tick(db_session, NOW)
    run2 = next(run for run in (await db_session.scalars(select(StudioRunRecord))).all() if str(again.id) in (run.request or {}).get("lead_ids", []))
    await qualify_leads.end(db_session, run2, status="succeeded", now=NOW, error=None, output={"accounts": [{"domain": "acme.example", "verdict": "Target"}]})
    await db_session.commit()
    await automation.tick(db_session, NOW)
    await db_session.refresh(again)
    assert again.assigned_to_id == sdr["us2"]


async def test_without_the_auto_accept_switch_the_answer_is_only_history_and_needs_review_waits_for_a_person(api, db_session):
    admin_id, _, _ = await _team(api, db_session)
    await _slot(db_session, "marketing.qualify")
    await _switch(db_session, admin_id, qualify_on=True)
    lead, maybe = await _lead(db_session, "x@a.example", domain="a.example"), await _lead(db_session, "y@b.example", domain="b.example")
    await automation.tick(db_session, NOW)
    run = (await db_session.scalars(select(StudioRunRecord))).one()

    await qualify_leads.end(db_session, run, status="succeeded", now=NOW, error=None, output={"others": [{"domain": "a.example", "verdict": "Non-target", "reason": "No"}, {"domain": "b.example", "verdict": "Needs review", "reason": "Unclear"}]})
    await db_session.commit()
    await automation.tick(db_session, NOW)
    await db_session.refresh(lead)
    await db_session.refresh(maybe)
    assert (lead.status, maybe.status) == ("pending", "pending")  # nothing acted on
    summaries = [e.summary for e in await activity.history(db_session, maybe.id)]
    assert any("Needs review" in line and "waits for Annie" in line for line in summaries)


async def test_a_slow_or_silent_agent_never_loses_a_lead_it_is_resent_three_times_then_waits_for_a_person(api, db_session):
    admin_id, _, _ = await _team(api, db_session)
    await _slot(db_session, "marketing.qualify")
    await _switch(db_session, admin_id, qualify_on=True)
    lead = await _lead(db_session, "x@a.example", domain="a.example")
    assert await automation.tick(db_session, NOW) == 1
    assert await automation.tick(db_session, NOW + timedelta(minutes=5)) == 0  # too soon to resend
    assert await automation.tick(db_session, NOW + timedelta(minutes=20)) == 1
    assert await automation.tick(db_session, NOW + timedelta(minutes=40)) == 1
    assert await automation.tick(db_session, NOW + timedelta(minutes=60)) == 0
    await db_session.refresh(lead)
    assert lead.status == "pending"
    assert any(e.kind == "qualification_run" and "gave no answer after 3 tries" in e.summary for e in await activity.history(db_session, lead.id))


async def test_a_fit_lead_with_no_country_waits_for_the_location_lookup_then_goes_by_its_answer_or_the_arrival_hour(api, db_session):
    admin_id, _, sdr = await _team(api, db_session)
    await _slot(db_session, "marketing.qualify")
    await _slot(db_session, location.SLOT)
    await _switch(db_session, admin_id, qualify_on=True, auto_accept_on=True, location_on=True, exa_daily_cap=2, exa_alert_at=1)
    lead = await _lead(db_session, "x@a.example", domain="a.example", received=datetime(2026, 12, 1, 6, 0, tzinfo=UTC))  # arrived in the India day
    activity.add(db_session, lead.id, "fit", "Fit")
    await db_session.commit()
    sent = await automation.tick(db_session, NOW)  # qualification is not asked again (a fit exists), the location lookup is
    run = (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == location.SLOT))).one()
    assert sent >= 1 and run.request["run_type"] == "lead_location"
    payload = await location.build(db_session, run, NOW)
    assert payload["allow_exa"] is True and payload["leads"][0]["lead_id"] == str(lead.id)
    await db_session.refresh(lead)
    assert lead.status == "pending"  # it waits for the answer
    await location.finish(db_session, run, status="succeeded", error=None, now=NOW, output={"leads": [{"lead_id": str(lead.id), "location": "Austin, Texas", "country_code": "US", "source": "exa", "confidence": "high"}]})
    await db_session.commit()
    assert (await location.build(db_session, run, NOW))["allow_exa"] is True  # 1 of 2 used
    await automation.tick(db_session, NOW)
    await db_session.refresh(lead)
    assert (lead.status, lead.assigned_to_id) == ("marketing_lead", sdr["us1"])  # the lookup said US, though it arrived in the India day
    assert any("found US" in e.summary for e in await activity.history(db_session, lead.id))
    # A lookup that finds nothing: by the arrival hour.
    other = await _lead(db_session, "z@b.example", domain="b.example", received=datetime(2026, 12, 1, 6, 0, tzinfo=UTC))
    activity.add(db_session, other.id, "fit", "Fit")
    await db_session.commit()
    await automation.tick(db_session, NOW)
    run2 = next(run for run in (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == location.SLOT))).all() if str(other.id) in run.request["lead_ids"])
    await location.finish(db_session, run2, status="succeeded", error=None, now=NOW, output={"leads": []})
    await db_session.commit()
    await automation.tick(db_session, NOW)
    await db_session.refresh(other)
    assert (other.status, other.assigned_to_id) == ("marketing_lead", sdr["abroad"])


async def test_the_exa_cap_stops_exa_in_the_payload_not_the_lead(api, db_session):
    admin_id, _, _ = await _team(api, db_session)
    await _switch(db_session, admin_id, exa_daily_cap=1, exa_alert_at=1)
    lead = await _lead(db_session, "x@a.example", domain="a.example")
    activity.add(db_session, lead.id, "location_found", "Found", detail={"source": "exa", "country_code": "US"})
    await db_session.commit()
    from gtm.modules.sourcing.models import StudioRunRecord as Run

    run = Run(job_slot=location.SLOT, status="queued", section="sales", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"run_type": "lead_location", "lead_ids": [str(lead.id)]})
    db_session.add(run)
    await db_session.commit()
    assert (await location.build(db_session, run, datetime.now(UTC).replace(tzinfo=None)))["allow_exa"] is False


async def test_an_approver_overturns_a_not_a_fit_and_the_history_says_who(api, db_session):
    admin_id, token, sdr = await _team(api, db_session)
    await _switch(db_session, admin_id, auto_accept_on=True)
    lead = await _lead(db_session, "x@a.example", domain="a.example", country="India")
    lead.status, lead.reason = "not_a_fit", "Too small"
    await db_session.commit()
    outcome = await api.post(f"/api/v2/intake/leads/{lead.id}/overturn", headers=bearer(token))
    assert outcome.status_code == 200 and outcome.json() == {"result": "assigned"}
    await db_session.refresh(lead)
    assert (lead.status, lead.assigned_to_id, lead.reason) == ("marketing_lead", sdr["abroad"], None)
    history = (await api.get(f"/api/v2/intake/leads/{lead.id}/history", headers=bearer(token))).json()
    assert sorted(e["kind"] for e in history) == sorted(["arrived", "annie_overturned", "fit", "assigned", "research_started"]) and any("Annie Admin" in e["summary"] for e in history if e["kind"] == "annie_overturned")
    assert (await api.post(f"/api/v2/intake/leads/{lead.id}/overturn", headers=bearer(token))).status_code == 422  # only a Not a fit


async def test_the_switches_are_admin_only_and_turning_qualification_on_never_sweeps_older_leads(api, db_session):
    admin_id, token, _ = await _team(api, db_session)
    ae = token_for(await make_user(db_session, role="ae"), "ae")
    assert (await api.get("/api/v2/intake/automation", headers=bearer(ae))).status_code == 403
    got = await api.get("/api/v2/intake/automation", headers=bearer(token))
    assert got.status_code == 200, got.text
    off = got.json()
    assert (off["qualify_on"], off["auto_accept_on"], off["location_slot_ready"]) == (False, False, False)
    assert (await api.put("/api/v2/intake/automation", json={"exa_daily_cap": 10, "exa_alert_at": 50}, headers=bearer(token))).status_code == 422
    on = (await api.put("/api/v2/intake/automation", json={"qualify_on": True}, headers=bearer(token))).json()
    assert on["qualify_on"] is True
    assert (await automation.load(db_session)).active_since is not None
    assert (await db_session.execute(text("SELECT count(*) FROM studio_job_slots WHERE key = 'marketing.location' AND enabled = false"))).scalar_one() == 1
    assert (await db_session.execute(text("SELECT count(*) FROM studio_job_slots WHERE key = 'marketing.qualify' AND enabled = false AND studio_id IS NULL"))).scalar_one() == 1  # seeded off, no agent


async def _fit_lead(api, db_session, *, country="United States", domain="northwind.example"):
    admin_id, token, sdr = await _team(api, db_session)
    await _switch(db_session, admin_id, qualify_on=True, auto_accept_on=True)
    lead = await _lead(db_session, f"cy@{domain}", domain=domain, country=country)
    activity.add(db_session, lead.id, "fit", "Fit")
    await db_session.commit()
    return admin_id, token, sdr, lead


async def test_an_accepted_lead_adds_its_company_to_sales_sourcing_tagged_marketing_and_converts_when_annie_assigns_it(api, db_session):
    from gtm.modules.intake import follow_up
    from gtm.modules.sourcing.models import SourcingAccountRecord

    admin_id, _, sdr, lead = await _fit_lead(api, db_session)
    await automation.tick(db_session, NOW)
    row = await db_session.scalar(select(SourcingAccountRecord).where(SourcingAccountRecord.domain == "northwind.example"))
    assert (row.section, row.status, row.channel, row.source_id) == ("sales", "agency_review", "marketing", f"lead:{lead.id}")
    assert any(e.kind == "research_started" and "tagged marketing" in e.summary for e in await activity.history(db_session, lead.id))
    # Annie approves and assigns the row: the lead is Converted.
    await follow_up.converted(db_session, row, admin_id, NOW)
    await db_session.commit()
    await db_session.refresh(lead)
    assert lead.status == "converted"
    assert [e.kind for e in await activity.history(db_session, lead.id)].count("converted") == 1
    # A second lead for a company already in Sales sourcing adds nothing.
    other = await _lead(db_session, "al@northwind.example", domain="northwind.example", country="USA")
    activity.add(db_session, other.id, "fit", "Fit")
    await db_session.commit()
    await automation.tick(db_session, NOW)
    assert len((await db_session.scalars(select(SourcingAccountRecord).where(SourcingAccountRecord.domain == "northwind.example"))).all()) == 1


async def test_the_chat_post_needs_its_switch_and_its_space_and_tags_the_sdr(api, db_session, monkeypatch):
    from gtm.integrations import google_chat
    from gtm.modules.intake import follow_up
    from gtm.modules.notifications.models import ChatSpaceRecord
    from gtm.platform.secrets import seal

    posted: list[str] = []

    async def fake_post(url: str, text_: str) -> None:
        posted.append(text_)

    monkeypatch.setattr(google_chat, "post", fake_post)
    monkeypatch.setattr(google_chat, "allowed_here", lambda url: True)
    admin_id, _, sdr, lead = await _fit_lead(api, db_session)
    person = await db_session.get(follow_up.UserRecord, sdr["us1"])
    cfg = await automation.load(db_session)
    assert await follow_up.chat_post(db_session, lead, person, cfg, NOW) == "off"
    await _switch(db_session, admin_id, chat_post_on=True)
    assert await follow_up.chat_post(db_session, lead, person, cfg, NOW) == "no_space"  # the seeded space is off and has no webhook
    space = await db_session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == "marketing_leads"))
    assert space is not None and space.enabled is False
    space.enabled, space.webhook_sealed = True, seal("https://chat.googleapis.com/v1/spaces/AAA/messages?key=k&token=t")
    await db_session.commit()
    assert await follow_up.chat_post(db_session, lead, person, cfg, NOW) == "posted"
    assert posted and "Marketing lead received" in posted[0]
    assert person.name in posted[0] and "<users/" not in posted[0]  # no Chat ID in Settings: the name in plain words, never a tag that cannot notify anyone
    from gtm.modules.notifications import settings as notification_settings

    (await notification_settings.load(db_session)).chat_user_ids = {person.email.lower(): "users/1234567890"}
    await db_session.commit()
    assert await follow_up.chat_post(db_session, lead, person, cfg, NOW) == "posted"
    assert "<users/1234567890>" in posted[-1] and person.email not in posted[-1]  # the numeric Chat ID makes a real mention
    (await notification_settings.load(db_session)).chat_user_ids = {person.email.lower(): person.email}
    await db_session.commit()
    assert await follow_up.chat_post(db_session, lead, person, cfg, NOW) == "posted" and "<users/" not in posted[-1]  # an email is not an ID


async def test_leads_use_only_the_marketing_qualify_slot_and_an_off_slot_leaves_the_lead_waiting(api, db_session):
    admin_id, token, _ = await _team(api, db_session)
    lead = await _lead(db_session, "w@northwind.example")
    await _switch(db_session, admin_id, qualify_on=True)
    await _slot(db_session, "sourcing.qualify")  # the account-research slot on, the lead slot off (seeded): nothing is sent for the lead
    assert await automation.tick(db_session, NOW) == 0
    assert (await db_session.scalars(select(StudioRunRecord))).all() == [] and (await db_session.get(Lead, lead.id)).status == "pending"
    assert (await api.get("/api/v2/intake/automation", headers=bearer(token))).json()["qualify_slot_ready"] is False
    await _slot(db_session, "marketing.qualify")
    assert await automation.tick(db_session, NOW) == 1
    run = (await db_session.scalars(select(StudioRunRecord))).one()
    assert run.job_slot == "marketing.qualify" and run.request["lead_ids"] == [str(lead.id)]
    assert (await api.get("/api/v2/intake/automation", headers=bearer(token))).json()["qualify_slot_ready"] is True
    slot = await db_session.get(StudioJobSlotRecord, "sourcing.qualify")
    assert slot.enabled is True and slot.studio_id == "agent-x"  # untouched by leads


async def test_the_run_machinery_sends_marketing_qualify_runs_to_the_lead_qualifier(api, db_session):
    from gtm.modules.sourcing import runs

    admin_id, _, _ = await _team(api, db_session)
    await _lead(db_session, "d@northwind.example")
    await _switch(db_session, admin_id, qualify_on=True)
    await _slot(db_session, "marketing.qualify")
    await automation.tick(db_session, NOW)
    run = (await db_session.scalars(select(StudioRunRecord))).one()
    payload = await runs._payload_for(db_session, run, NOW)
    assert payload["accounts"][0]["domain"] == "northwind.example"
    await runs.finish(db_session, run, status="succeeded", output={"accounts": [{"domain": "northwind.example", "verdict": "Target", "tier": "A"}]}, error=None, now=NOW)
    assert run.status == "succeeded" and run.counts["answered"] == 1
