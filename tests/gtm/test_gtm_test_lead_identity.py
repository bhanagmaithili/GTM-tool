"""Test leads are judged and filed as the company typed on them, never by our own domain; a chosen Type of lead decides the side (fixes 1, 2 and 4 of the eight)."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from gtm.modules.intake import qualify_leads, service, test_identity
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.models import LeadActivityRecord as Event
from gtm.modules.intake.schemas import LeadIn
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.factories import bearer, make_user, token_for

NOW = datetime(2026, 12, 1, 16, 0)


def test_a_stand_in_address_is_the_company_and_our_own_domains_are_known():
    assert test_identity.stand_in("ZZ Test Partner Co") == "zztestpartnerco.example" and test_identity.stand_in("  ") is None and test_identity.stand_in(None) is None
    assert test_identity.is_own_domain("beacon.li") and test_identity.is_own_domain("beaconli.com") and not test_identity.is_own_domain("acme.example") and not test_identity.is_own_domain(None)


async def test_internal_test_leads_with_different_companies_are_different_companies(db_session):
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    leads = [LeadIn(email="rakesh+zztest1@beacon.li", company="ZZ Test Content Co", name="Cy One"), LeadIn(email="rakesh+zztest2@beacon.li", company="ZZ Test Partner Co", name="Pat Two"),
             LeadIn(email="rakesh+zztest3@beacon.li", company="ZZ Typed Site", website="https://typed-site.example", name="Sam Three"), LeadIn(email="rakesh+zztest4@beacon.li", name="No Company")]
    await service.receive(db_session, leads, imported_by=admin)
    rows = {row.email: row for row in (await db_session.scalars(select(Lead))).all()}
    assert all(row.is_test for row in rows.values())
    assert [rows[f"rakesh+zztest{n}@beacon.li"].domain for n in (1, 2, 3, 4)] == ["zztestcontentco.example", "zztestpartnerco.example", "typed-site.example", None]


async def test_the_qualifier_is_asked_per_company_and_each_lead_gets_only_its_own_answer(db_session):
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    await service.receive(db_session, [LeadIn(email="rakesh+zztest1@beacon.li", company="ZZ Test Content Co", name="Cy One", lead_type="content_download"),
                                       LeadIn(email="rakesh+zztest2@beacon.li", company="ZZ Test Partner Co", name="Pat Two")], imported_by=admin)
    content, partner = [(await db_session.scalar(select(Lead).where(Lead.company_name == name))) for name in ("ZZ Test Content Co", "ZZ Test Partner Co")]
    legacy = Lead(source="import", email="rakesh+zztest9@beacon.li", company_name="ZZ Old Co", domain="beacon.li", is_test=True, status="pending", raw={}, received_at=datetime(2026, 12, 1, tzinfo=UTC))
    db_session.add(legacy)
    await db_session.flush()
    assert qualify_leads._domain(legacy) == "zzoldco.example"  # a test lead stored with our domain is still judged as its company
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="marketing.qualify", workflow_id="w", status="running", section="sales", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"run_type": "qualify", "lead_ids": [str(content.id), str(partner.id)]})
    db_session.add(run)
    await db_session.flush()
    asked = (await qualify_leads.build(db_session, run))["accounts"]
    assert {a["domain"]: (a["company_name"], a["past_context"]["lead"]["test_lead"], a["past_context"]["lead"]["lead_type"]) for a in asked} == {
        "zztestcontentco.example": ("ZZ Test Content Co", True, "content_download"), "zztestpartnerco.example": ("ZZ Test Partner Co", True, None)}
    await qualify_leads.end(db_session, run, status="succeeded", now=NOW, error=None, output={"accounts": [
        {"domain": "zztestcontentco.example", "verdict": "Target", "reason": "A content buyer"},
        {"domain": "zztestpartnerco.example", "verdict": "Needs review", "reason": "Partner words", "side": "partnership", "motion": "M3", "partner_fit": "strong"}]})
    await db_session.commit()
    said = {lead.id: [e.summary for e in (await db_session.scalars(select(Event).where(Event.lead_id == lead.id, Event.kind == "qualification_run"))).all()] for lead in (content, partner)}
    assert "A content buyer" in said[content.id][0] and "Partner words" not in said[content.id][0]
    assert "Partner words" in said[partner.id][0] or "partner" in said[partner.id][0].lower()
    await db_session.refresh(content)
    assert content.side != "partnership"


async def test_a_chosen_type_decides_the_side_and_the_qualifier_cannot_move_it(api, db_session):
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    head = bearer(token_for(admin, "admin"))
    made = await api.post("/api/v2/intake/leads/add", json={"email": "reader@northwind.example", "company": "Northwind", "lead_type": "content_download", "asset": "Big Book"}, headers=head)
    assert made.status_code == 200
    lead = await db_session.get(Lead, uuid.UUID(made.json()["id"]))
    assert (lead.side, lead.motion, lead.side_set_by_id) == ("sales", "M1", admin)
    from gtm.modules.intake import side

    assert await side.apply_answer(db_session, lead, {"side": "partnership", "motion": "M3", "also_partner": False, "partner_fit": "strong", "side_reason": None, "partner_fit_reason": None}, "Target", None, "r") is False
    assert lead.side == "sales"
    partner = await api.post("/api/v2/intake/leads/add", json={"email": "p@si.example", "company": "SI Co", "lead_type": "partnership"}, headers=head)
    assert (await db_session.get(Lead, uuid.UUID(partner.json()["id"]))).side == "partnership"
    untyped = await api.post("/api/v2/intake/leads/add", json={"email": "u@other.example", "company": "Other Co"}, headers=head)
    assert (await db_session.get(Lead, uuid.UUID(untyped.json()["id"]))).side_set_by_id is None


async def test_a_non_target_lead_with_an_unclear_side_is_set_aside_but_a_possible_partner_is_kept(db_session):
    from gtm.modules.intake import automation

    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    await service.receive(db_session, [LeadIn(email="a@nothing.example", company="Nothing Co", name="A One"), LeadIn(email="b@maybe.example", company="Maybe Co", name="B Two")], imported_by=admin)
    nothing, maybe = [(await db_session.scalar(select(Lead).where(Lead.company_name == name))) for name in ("Nothing Co", "Maybe Co")]
    (await automation.load(db_session)).auto_accept_on = True
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="marketing.qualify", workflow_id="w", status="running", section="sales", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"run_type": "qualify", "lead_ids": [str(nothing.id), str(maybe.id)]})
    db_session.add(run)
    await db_session.flush()
    await qualify_leads.end(db_session, run, status="succeeded", now=NOW, error=None, output={"accounts": [
        {"domain": "nothing.example", "verdict": "Non-target", "reason": "Not our buyer"},
        {"domain": "maybe.example", "verdict": "Non-target", "reason": "Not a buyer", "side": "partnership", "motion": "M3", "partner_fit": "possible"}]})
    await db_session.commit()
    await db_session.refresh(nothing)
    await db_session.refresh(maybe)
    assert nothing.status == "not_a_fit" and maybe.status == "pending"
    assert run.counts["qualified_count"] == 2  # the run log shows what was answered


async def test_a_test_lead_makes_no_partner_account_and_posts_nothing(db_session):
    from gtm.modules.intake import follow_up, side

    lead = Lead(source="import", email="rakesh+zztest2@beacon.li", company_name="ZZ Test Partner Co", domain="zztestpartnerco.example", is_test=True, status="pending", side="partnership", motion="M3", raw={}, received_at=datetime(2026, 12, 1, tzinfo=UTC))
    db_session.add(lead)
    await db_session.flush()
    assert await side.accept_partner(db_session, lead, None, None, NOW) == "test" and lead.account_id is None
    assert await follow_up.chat_post(db_session, lead, None, type("C", (), {"chat_post_on": True})(), NOW) == "test"
