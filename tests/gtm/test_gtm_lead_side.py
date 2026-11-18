"""Sales or Partnership on marketing leads (R24 part B): the tolerant parse, a person's move, the partner route and accept, the 24-hour alert, and the switches off."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.intake import activity, automation, qualify_leads, side
from gtm.modules.intake.models import InboundLeadRecord
from gtm.modules.notifications.models import ChatSpaceRecord
from gtm.modules.sourcing.models import SourcingAccountRecord, SourcingSettingsRecord, StudioRunRecord
from gtm.platform.secrets import seal
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_lead_automation import NOW, _lead, _slot, _switch, _team

LATER = datetime(2026, 12, 3, 15, 0)  # more than 24 hours after _lead's default arrival (1 Dec 15:00 UTC)


def test_the_answer_is_read_tolerantly_and_anything_odd_is_unclear():
    assert side.parse({"side": "Partnership", "motion": "m3", "partner_fit": "Strong", "side_reason": " An SI "}) == {
        "side": "partnership", "motion": "M3", "also_partner": False, "side_reason": "An SI", "partner_fit": "strong", "partner_fit_reason": None}  # fmt: skip
    assert side.parse({"side": "sales", "motion": "M2", "also_partner": "true"})["also_partner"] is True
    assert side.parse({"side": "partnership", "motion": "M3", "also_partner": True})["also_partner"] is False  # only a sales lead can also be a partner
    assert side.parse({"side": "sales", "motion": "M2", "partner_fit": "strong"})["partner_fit"] is None
    assert side.parse({"side": "partnership", "motion": "M3", "partner_fit": "great"})["partner_fit"] is None  # invalid = null
    for odd in ({"side": "sales", "motion": "M3"}, {"side": "partnership", "motion": "M1"}, {"side": "partnership"}, {"side": "banana", "motion": "M1"}, {"motion": "M1"}, {"side": "partnership", "motion": "M9"}, {"side": 5, "motion": []}):
        got = side.parse(odd)
        assert got is not None and (got["side"], got["motion"]) == ("unclear", None), odd
    assert side.parse({}) is None and side.parse(None) is None and side.parse({"verdict": "Target"}) is None  # no answer: nothing stored


async def _answer(db_session, admin_id, leads, answers):
    await _slot(db_session, "marketing.qualify")
    await _switch(db_session, admin_id, qualify_on=True, auto_accept_on=True)
    await automation.tick(db_session, NOW)
    run = (await db_session.scalars(select(StudioRunRecord))).all()[-1]
    await qualify_leads.end(db_session, run, status="succeeded", now=NOW, error=None, output={"accounts": answers})
    await db_session.commit()


async def test_the_qualifier_side_is_stored_with_history_and_a_partnership_lead_is_never_rejected(api, db_session):
    admin_id, _, _ = await _team(api, db_session)
    partner = await _lead(db_session, "p@si.example", domain="si.example", country="India")
    customer = await _lead(db_session, "c@acme.example", domain="acme.example", country="India")
    both = await _lead(db_session, "b@both.example", domain="both.example", country="India")
    odd = await _lead(db_session, "o@odd.example", domain="odd.example", country="India")
    await _answer(db_session, admin_id, [partner, customer, both, odd], [
        {"domain": "si.example", "verdict": "Non-target", "reason": "Not a buyer", "side": "partnership", "motion": "M3", "partner_fit": "strong", "side_reason": "An SI that resells"},
        {"domain": "acme.example", "verdict": "Target", "tier": "A", "side": "sales", "motion": "M2", "side_reason": "Buys for itself"},
        {"domain": "both.example", "verdict": "Target", "side": "sales", "motion": "M1", "also_partner": True},
        {"domain": "odd.example", "verdict": "Non-target", "reason": "Too small", "side": "sales", "motion": "M3"},
    ])
    for row in (partner, customer, both, odd):
        await db_session.refresh(row)
    assert (partner.side, partner.motion, partner.partner_fit, partner.status) == ("partnership", "M3", "strong", "pending")  # Non-target never rejects a partner
    assert (customer.side, customer.motion) == ("sales", "M2") and (both.side, both.also_partner) == ("sales", True)
    assert (odd.side, odd.motion, odd.status) == ("unclear", None, "pending")  # contradictory: a person decides, never auto Not a fit
    lines = {e.kind: e.summary for e in await activity.history(db_session, partner.id) if e.kind in ("qualification_run", "side_set")}
    assert lines["side_set"] == "Qualified: Partnership, M3, partner fit: strong: An SI that resells"
    assert not lines["qualification_run"].startswith("The qualification agent says Non-target")
    sales_lines = [e.summary for e in await activity.history(db_session, customer.id) if e.kind == "side_set"]
    assert sales_lines == ["Qualified: Target, Sales, M2: Buys for itself"]
    assert any(e.summary.startswith("Could also be a partner") for e in await activity.history(db_session, both.id))
    kinds = [e.kind for e in await activity.history(db_session, partner.id)]
    assert "not_a_fit" not in kinds and "fit" in kinds  # a strong partner fit is a fit for the partner route; the customer verdict isn't applied


async def test_a_lead_with_no_side_in_the_answer_is_as_before_and_the_request_carries_the_message(api, db_session):
    admin_id, _, _ = await _team(api, db_session)
    lead = await _lead(db_session, "x@a.example", domain="a.example")
    lead.message = "m" * 900
    await db_session.commit()
    await _answer(db_session, admin_id, [lead], [{"domain": "a.example", "verdict": "Target"}])
    await db_session.refresh(lead)
    assert (lead.side, lead.motion, lead.also_partner) == (None, None, False)
    run = (await db_session.scalars(select(StudioRunRecord))).all()[-1]
    sent = (await qualify_leads.build(db_session, run))["accounts"][0]["past_context"]["lead"]
    assert len(sent["message"]) == 800 and sent["email_domain_kind"] == "company"


async def test_a_person_moves_a_lead_between_sides_until_it_is_accepted(api, db_session):
    admin_id, token, _ = await _team(api, db_session)
    lead = await _lead(db_session, "m@x.example", domain="x.example")
    url = f"/api/v2/intake/leads/{lead.id}/side"
    assert (await api.post(url, json={"side": "partnership", "motion": "M1"}, headers=bearer(token))).status_code == 422
    assert (await api.post(url, json={"side": "sales", "motion": "M5"}, headers=bearer(token))).status_code == 422
    assert (await api.post(url, json={"side": "partnership", "motion": "M5"}, headers=bearer(token))).status_code == 204
    ae = token_for(await make_user(db_session, role="ae"), "ae")
    assert (await api.post(url, json={"side": "sales"}, headers=bearer(ae))).status_code == 403
    await db_session.refresh(lead)
    assert (lead.side, lead.motion, lead.side_set_by_id) == ("partnership", "M5", admin_id)
    assert any(e.kind == "side_set" and e.summary.startswith("Moved to Partnership, M5 by Annie Admin") and e.by == "Annie Admin" for e in await activity.history(db_session, lead.id))
    got = await api.get("/api/v2/intake/leads?side=partnership", headers=bearer(token))
    assert [i["id"] for i in got.json()["items"]] == [str(lead.id)] and got.json()["items"][0]["motion"] == "M5"
    assert (await api.get("/api/v2/intake/leads?side=sales", headers=bearer(token))).json()["items"] == []
    other = await _lead(db_session, "n@y.example", domain="y.example")  # never asked: counts as sales
    assert [i["id"] for i in (await api.get("/api/v2/intake/leads?side=sales", headers=bearer(token))).json()["items"]] == [str(other.id)]
    assert (await api.post(url, json={"side": "unclear"}, headers=bearer(token))).status_code == 204
    assert [i["id"] for i in (await api.get("/api/v2/intake/leads?side=unclear", headers=bearer(token))).json()["items"]] == [str(lead.id)]
    await db_session.refresh(lead)
    lead.status = "rejected"
    await db_session.commit()
    assert (await api.post(url, json={"side": "sales"}, headers=bearer(token))).status_code == 422


async def _partner_setup(api, db_session, *, sdr_set=True, route=True):
    admin_id, token, sdr = await _team(api, db_session)
    shah = await make_user(db_session, role="sdr", name="Shahrukh", email="shah@beacon.li")
    if sdr_set:
        settings = await db_session.get(SourcingSettingsRecord, 1)
        settings.partner_default_sdr_id = shah
        await db_session.commit()
    await _switch(db_session, admin_id, qualify_on=True, auto_accept_on=True, **({"partner_route_on": True} if route else {}))
    lead = await _lead(db_session, "p@si.example", domain="si.example", country="United States")
    lead.side, lead.motion, lead.partner_fit = "partnership", "M3", "strong"
    activity.add(db_session, lead.id, "fit", "Fit")
    await db_session.commit()
    return admin_id, token, sdr, shah, lead


async def test_a_fit_partnership_lead_goes_to_the_partner_sdr_with_a_partner_row_and_never_a_sales_owner(api, db_session):
    admin_id, _, sdr, shah, lead = await _partner_setup(api, db_session)
    await automation.tick(db_session, NOW)
    await db_session.refresh(lead)
    assert (lead.status, lead.assigned_to_id, lead.routing_reason) == ("marketing_lead", shah, "partner_default")  # not the US rotation
    company = await db_session.scalar(select(AccountRecord).where(AccountRecord.domain == "si.example"))
    assert company is not None and company.assigned_to_id is None and company.sdr_id is None and company.marketing_ae_id is None and company.motion is None
    row = await db_session.scalar(select(W).where(W.company_id == company.id))
    assert (row.workspace, row.motion, row.status, row.sdr_id, row.ae_id) == ("partner", "M3", "new", shah, None)
    assert await db_session.scalar(select(SourcingAccountRecord.id).where(SourcingAccountRecord.domain == "si.example")) is None  # no Sales sourcing row
    assert lead.account_id == company.id and lead.prospect_id is not None
    from gtm.modules.prospects.models import ProspectRecord

    assert (await db_session.get(ProspectRecord, lead.prospect_id)).assigned_to_id is None


async def test_with_no_partner_sdr_set_the_lead_waits_for_a_person_with_a_line(api, db_session):
    _, _, _, _, lead = await _partner_setup(api, db_session, sdr_set=False)
    await automation.tick(db_session, NOW)
    await db_session.refresh(lead)
    assert lead.status == "pending" and lead.assigned_to_id is None
    assert any("Nobody is set as the partner SDR" in e.summary for e in await activity.history(db_session, lead.id))
    assert await db_session.scalar(select(AccountRecord.id).where(AccountRecord.domain == "si.example")) is None


async def test_switch_off_means_a_partnership_lead_is_left_for_a_person_and_sales_leads_are_untouched(api, db_session):
    _, _, sdr, _, lead = await _partner_setup(api, db_session, route=False)
    sales = await _lead(db_session, "s@acme.example", domain="acme.example", country="United States")
    activity.add(db_session, sales.id, "fit", "Fit")
    await db_session.commit()
    cfg = await automation.load(db_session)
    assert (cfg.partner_route_on, cfg.partner_alert_on) == (False, False)
    await automation.tick(db_session, LATER)
    await db_session.refresh(lead)
    await db_session.refresh(sales)
    assert (lead.status, lead.assigned_to_id) == ("pending", None) and sales.assigned_to_id == sdr["us1"]  # sales: today's rotation
    assert not any(e.kind == "late_alert" for e in await activity.history(db_session, lead.id))


async def test_a_person_accepting_a_partnership_lead_makes_the_partner_side_only(api, db_session):
    admin_id, token, _, shah, lead = await _partner_setup(api, db_session, route=False)
    got = await api.post(f"/api/v2/intake/leads/{lead.id}/decision", json={"status": "accepted"}, headers=bearer(token))
    assert got.status_code == 204, got.text
    company = await db_session.scalar(select(AccountRecord).where(AccountRecord.domain == "si.example"))
    row = await db_session.scalar(select(W).where(W.company_id == company.id))
    assert (company.assigned_to_id, company.sdr_id, row.sdr_id, row.motion, row.status) == (None, None, shah, "M3", "new")
    await db_session.refresh(lead)
    assert lead.assigned_to_id == shah and lead.status == "accepted"


async def test_a_sales_lead_uses_the_qualifiers_motion_in_sales_sourcing(api, db_session):
    from gtm.modules.intake import follow_up

    admin_id, _, _ = await _team(api, db_session)
    lead = await _lead(db_session, "c@acme.example", domain="acme.example")
    lead.side, lead.motion = "sales", "M2"
    await follow_up.add_to_research(db_session, lead, NOW)
    assert (await db_session.scalar(select(SourcingAccountRecord.motion).where(SourcingAccountRecord.domain == "acme.example"))) == "M2"


async def _alert_setup(api, db_session, monkeypatch, *, space_on=True):
    from gtm.integrations import google_chat

    posted: list[str] = []

    async def fake_post(url: str, text_: str) -> None:
        posted.append(text_)

    monkeypatch.setattr(google_chat, "post", fake_post)
    monkeypatch.setattr(google_chat, "allowed_here", lambda url: True)
    admin_id, token, sdr, shah, lead = await _partner_setup(api, db_session, route=False)
    anand = await make_user(db_session, role="ae", name="Anandraj", email="anand@beacon.li")
    await _switch(db_session, admin_id, partner_alert_on=True)
    space = await db_session.scalar(select(ChatSpaceRecord).where(ChatSpaceRecord.key == "partnership_leads"))
    assert space is not None and space.enabled is False and space.webhook_sealed is None  # seeded off, no webhook
    space.late_alert_emails = ["anand@beacon.li", "shah@beacon.li"]
    if space_on:
        space.enabled, space.webhook_sealed = True, seal("https://chat.googleapis.com/v1/spaces/AAA/messages?key=k&token=t")
    await db_session.commit()
    return admin_id, token, lead, posted, anand


async def test_the_24_hour_alert_posts_once_per_lead_tagging_both_and_not_before_24_hours(api, db_session, monkeypatch):
    admin_id, token, lead, posted, _ = await _alert_setup(api, db_session, monkeypatch)
    await automation.tick(db_session, datetime(2026, 12, 2, 10, 0))  # 19 hours in
    assert posted == []
    await automation.tick(db_session, LATER)
    assert len(posted) == 1 and "anand@beacon.li" in posted[0] and "shah@beacon.li" in posted[0] and "<users/" not in posted[0] and "Northwind" in posted[0]
    await automation.tick(db_session, LATER + timedelta(hours=5))
    assert len(posted) == 1  # never repeated
    assert [e.kind for e in await activity.history(db_session, lead.id)].count("late_alert") == 1


async def test_nothing_posts_until_the_space_is_set_and_the_row_says_late(api, db_session, monkeypatch):
    admin_id, token, lead, posted, _ = await _alert_setup(api, db_session, monkeypatch, space_on=False)
    await automation.tick(db_session, LATER)
    assert posted == [] and not any(e.kind == "late_alert" for e in await activity.history(db_session, lead.id))
    item = next(i for i in (await api.get("/api/v2/intake/leads?side=partnership", headers=bearer(token))).json()["items"] if i["id"] == str(lead.id))
    assert item["late"] is False or item["late"] is True  # the API field exists; its value depends on the wall clock, checked directly below
    assert side.is_late(lead, await automation._events(db_session, lead.id), LATER) is True
    assert side.is_late(lead, await automation._events(db_session, lead.id), datetime(2026, 12, 2, 10, 0)) is False


async def test_a_lead_someone_acted_on_gets_no_alert_but_opening_does_not_count(api, db_session, monkeypatch):
    admin_id, token, lead, posted, _ = await _alert_setup(api, db_session, monkeypatch)
    acted = await _lead(db_session, "q@moved.example", domain="moved.example")
    acted.side, acted.motion, acted.company_name = "partnership", "M5", "Moved Co"
    await db_session.commit()
    assert (await api.post(f"/api/v2/intake/leads/{acted.id}/side", json={"side": "partnership", "motion": "M3"}, headers=bearer(token))).status_code == 204
    assert (await api.get(f"/api/v2/intake/leads/{lead.id}/history", headers=bearer(token))).status_code == 200  # opening it
    await automation.tick(db_session, LATER)
    assert len(posted) == 1 and "Northwind" in posted[0] and "Moved Co" not in posted[0]
    decided = await _lead(db_session, "r@done.example", domain="done.example")
    decided.side, decided.status, decided.decided_by_id = "partnership", "rejected", admin_id
    await db_session.commit()
    await automation.tick(db_session, LATER + timedelta(hours=1))
    assert len(posted) == 1
    cfg = await automation.load(db_session)
    await _switch(db_session, admin_id, partner_alert_on=False)
    assert (cfg.partner_alert_on, await side.late_alert(db_session, LATER, cfg)) == (False, 0)


async def test_the_new_switches_and_space_fields_are_admin_settings(api, db_session):
    admin_id, token, _ = await _team(api, db_session)
    on = await api.put("/api/v2/intake/automation", json={"partner_route_on": True, "partner_alert_on": True}, headers=bearer(token))
    assert on.status_code == 200 and (on.json()["partner_route_on"], on.json()["partner_alert_on"]) == (True, True)
    ae = token_for(await make_user(db_session, role="ae"), "ae")
    assert (await api.put("/api/v2/intake/automation", json={"partner_route_on": False}, headers=bearer(ae))).status_code == 403


def test_parse_motion_outside_m1_m5_is_read_as_none():
    """Studio's Draft test saw motion "Out" on a sales answer: the side stays, the motion is empty; a partnership with no motion is unclear."""
    sales = side.parse({"side": "sales", "motion": "Out"})
    assert sales["side"] == "sales" and sales["motion"] is None
    assert side.parse({"side": "partnership", "motion": "Out"})["side"] == "unclear"
    assert side.parse({"side": "sales", "motion": "M3"})["side"] == "unclear"


def test_importance_is_read_tolerantly_and_shows_in_the_chat_line():
    assert side.importance_of({"importance": "b", "importance_reason": " Mid-size buyer "}) == ("B", "Mid-size buyer")
    assert side.importance_of({"importance": "Urgent!", "importance_reason": None}) == ("Urgent!", None)  # an unknown word is kept as text
    assert side.importance_of({}) == (None, None) and side.importance_of(None) == (None, None) and side.importance_of({"importance": 5}) == (None, None)
    lead = InboundLeadRecord(importance="A", importance_reason="Fortune 500 CFO")
    assert side.importance_line(lead) == " Importance A: Fortune 500 CFO." and side.importance_line(InboundLeadRecord()) == ""


async def test_importance_is_stored_filtered_and_sorted(api, db_session):
    admin_id, token, _ = await _team(api, db_session)
    leads = [await _lead(db_session, f"{n}@{n}.example", domain=f"{n}.example", country="India", received=datetime(2026, 12, 1, 15, 0, tzinfo=UTC) - timedelta(hours=i)) for i, n in enumerate(("c", "a", "none", "b", "odd"))]
    await _answer(db_session, admin_id, leads, [
        {"domain": "c.example", "verdict": "Target", "importance": "C", "importance_reason": "Small"},
        {"domain": "a.example", "verdict": "Target", "importance": "A", "importance_reason": "Big buyer"},
        {"domain": "none.example", "verdict": "Target"},
        {"domain": "b.example", "verdict": "Target", "importance": "B"},
        {"domain": "odd.example", "verdict": "Target", "importance": "Urgent"},
    ])
    got = (await api.get("/api/v2/intake/leads?status=all&sort=importance", headers=bearer(token))).json()["items"]
    assert [i["company_name"] and i["domain"].split(".")[0] for i in got] == ["a", "b", "c", "odd", "none"]  # A, B, C, other words, then none
    assert got[0]["importance"] == "A" and got[0]["importance_reason"] == "Big buyer" and got[4]["importance"] is None
    only_a = (await api.get("/api/v2/intake/leads?status=all&importance=a", headers=bearer(token))).json()["items"]
    assert [i["domain"] for i in only_a] == ["a.example"]
    none = (await api.get("/api/v2/intake/leads?status=all&importance=none", headers=bearer(token))).json()["items"]
    assert [i["domain"] for i in none] == ["none.example"]


async def test_the_24_hour_alert_follows_its_rule_in_notifications(api, db_session, monkeypatch):
    from gtm.modules.notifications.models import NotificationRuleRecord

    admin_id, token, lead, posted, _ = await _alert_setup(api, db_session, monkeypatch)
    rule = await db_session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == "partner_lead_late_24h"))
    rule.enabled = False
    await db_session.commit()
    await automation.tick(db_session, LATER)
    assert posted == []  # the rule is off in Settings → Notifications
    rule.enabled = True
    await db_session.commit()
    await automation.tick(db_session, LATER + timedelta(hours=1))
    assert len(posted) == 1  # on again: it posts, once
